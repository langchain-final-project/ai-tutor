import AsyncStorage from '@react-native-async-storage/async-storage';
import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { WebView, type WebViewProps } from 'react-native-webview';
import { colors, fonts } from '../theme';
import { contentExams, loadContent } from './content';
import { readerCss, readerJs } from './generated/reader';
import { practiceHtml } from './html';
import { mergePracticeUpdate, normalizeStorage, permittedNavigation, validRoute, type PracticeMode, type Semester, type StorageValues } from './model';
import { createPracticeStorage } from './storage';
const attempts = createPracticeStorage(AsyncStorage);
export type PracticeReaderHandle = { back(): void };
type Props = { mode: PracticeMode; semester: Semester; initialHash?: string; accountKey: string; menu(): void; chooseSemester(): void };
export const PracticeReader = forwardRef<PracticeReaderHandle, Props>(function PracticeReader({ mode, semester, initialHash, accountKey, menu, chooseSemester }, ref) {
  const web = useRef<WebView<WebViewProps>>(null); const content = useMemo(() => loadContent(semester), [semester]);
  const exams = useMemo(() => contentExams(content), [content]);
  const key = accountKey + ':' + semester;
  const latest = useRef<StorageValues>({}); const sequence = useRef(0);
  const [initial, setInitial] = useState<StorageValues | null>(null);
  const [loadError, setLoadError] = useState(false); const [saveError, setSaveError] = useState(false);
  const [ready, setReady] = useState(false); const [failed, setFailed] = useState(false); const [reload, setReload] = useState(0);
  useImperativeHandle(ref, () => ({ back: () => { if (failed || !ready) menu(); else web.current?.injectJavaScript('window.didgoPracticeBack?.();true;'); } }), [failed, ready, menu]);
  useEffect(() => {
    let active = true;
    attempts.read(key, raw => Object.keys(raw as object).length === 0 || !!mergePracticeUpdate({}, raw, exams))
      .then(raw => { if (active) { const value = normalizeStorage(raw, exams); latest.current = value; setSaveError(attempts.hasUnsaved(key)); setInitial(value); } })
      .catch(() => { if (active) setLoadError(true); });
    return () => { active = false; };
  }, [key, exams, reload]);
  const source = useMemo(() => initial ? { html: practiceHtml(mode, semester, content, initial, readerJs, readerCss, validRoute(initialHash, mode, semester) ? initialHash : undefined), baseUrl: 'https://didgo.practice.local/' } : null, [mode, semester, content, initial, initialHash]);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  function persist(value: StorageValues) {
    latest.current = value; const current = ++sequence.current;
    void attempts.write(key, value).then(() => { if (mounted.current && current === sequence.current) setSaveError(false); }).catch(() => { if (mounted.current && current === sequence.current) setSaveError(true); });
  }
  if (loadError) return <View style={styles.center}><Text style={styles.text}>저장된 답안을 불러오지 못했어요.</Text><Pressable accessibilityRole="button" style={styles.retry} onPress={() => { setLoadError(false); setReload(x => x + 1); }}><Text style={styles.text}>다시 불러오기</Text></Pressable></View>;
  if (!source) return <View style={styles.center}><ActivityIndicator color={colors.navy} /><Text style={styles.text}>학습 자료를 준비하고 있어요.</Text></View>;
  return <View style={styles.fill}>
    {saveError && <View style={styles.notice}><Text accessibilityLiveRegion="polite" style={styles.error}>답안 저장에 실패했어요. 이 화면의 답안은 유지돼요.</Text><Pressable accessibilityRole="button" onPress={() => persist(latest.current)}><Text style={styles.text}>다시 저장</Text></Pressable></View>}
    {failed ? <View style={styles.center}><Text style={styles.text}>자료를 표시하지 못했어요.</Text><Pressable accessibilityRole="button" style={styles.retry} onPress={() => { setFailed(false); setReady(false); setInitial(null); setReload(x => x + 1); }}><Text style={styles.text}>다시 열기</Text></Pressable></View> : <WebView<WebViewProps>
      ref={web} source={source} style={styles.fill} javaScriptEnabled domStorageEnabled={false}
      originWhitelist={['*']} onShouldStartLoadWithRequest={request => permittedNavigation(request.url)}
      allowFileAccess={false} allowFileAccessFromFileURLs={false} allowUniversalAccessFromFileURLs={false}
      mixedContentMode="never" setSupportMultipleWindows={false} javaScriptCanOpenWindowsAutomatically={false}
      textZoom={100} onError={() => setFailed(true)} onContentProcessDidTerminate={() => setFailed(true)}
      onMessage={event => {
        if (event.nativeEvent.data.length > 60000) return;
        try {
          const message = JSON.parse(event.nativeEvent.data);
          if (message.type === 'ready') setReady(true);
          if (message.type === 'error') setFailed(true);
          if (message.type === 'menu') menu();
          if (message.type === 'semester') chooseSemester();
          if (message.type === 'route' && !validRoute(message.hash, mode, semester)) setFailed(true);
          if (message.type === 'storage') {
            const value = mergePracticeUpdate(latest.current, message.values, exams);
            if (value) persist(value);
            else setSaveError(true);
          }
        } catch { /* Ignore malformed reader messages. */ }
      }} />}
    {!ready && !failed && <View pointerEvents="none" style={styles.loading}><ActivityIndicator color={colors.navy} /></View>}
  </View>;
});
const styles = StyleSheet.create({ fill: { flex: 1, backgroundColor: colors.white }, center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24, gap: 18 }, text: { fontFamily: fonts.medium, color: colors.navy, fontSize: 13, lineHeight: 22 }, retry: { padding: 14, borderRadius: 12, backgroundColor: colors.yellow }, loading: { position: 'absolute', top: 15, right: 16 }, notice: { backgroundColor: '#FFF7DE', padding: 12, gap: 8 }, error: { color: colors.error, fontFamily: fonts.regular, fontSize: 12, lineHeight: 20 } });
