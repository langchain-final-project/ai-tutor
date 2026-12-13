import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { colors, fonts } from '../theme';
import { pickPhoto, ProblemPhoto } from './Photo';
import { questionApi } from './useQuestionFlow';
import { questionMessage, type PhotoAsset } from './api';
import { reviewedPhotoLines } from './state';
import type { Step } from './types';

export function WorkPhotoModal({ sessionId, close, apply }: { sessionId: number; close(): void; apply(lines: Pick<Step, 'text' | 'state'>[]): Promise<void> }) {
  const [asset, setAsset] = useState<PhotoAsset | null>(null); const [lines, setLines] = useState<Pick<Step, 'text' | 'state'>[] | null>(null);
  const [busy, setBusy] = useState(false); const [error, setError] = useState(''); const lock = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const readyLines = lines && reviewedPhotoLines(lines);
  useEffect(() => () => controller.current?.abort(), []);
  async function select(camera: boolean) {
    if (lock.current) return; lock.current = true; setBusy(true); setError('');
    try { const photo = await pickPhoto(camera); if (photo) { setAsset(photo); setLines(null); } }
    catch (e) { setError(questionMessage(e)); }
    finally { lock.current = false; setBusy(false); }
  }
  async function recognize() {
    if (!asset || lock.current) return; lock.current = true; setBusy(true); setError('');
    const c = new AbortController(); controller.current = c;
    try { const result = await questionApi.workPhoto(sessionId, asset, c.signal); if (!c.signal.aborted) setLines(result.lines); }
    catch (e) { if (!c.signal.aborted) setError(questionMessage(e)); }
    finally { lock.current = false; setBusy(false); }
  }
  async function accept() {
    if (!readyLines || lock.current) return; lock.current = true; setBusy(true); setError('');
    try { await apply(readyLines); close(); }
    catch (e) { setError(questionMessage(e)); lock.current = false; setBusy(false); }
  }
  return <Modal transparent animationType="fade" onRequestClose={() => { if (!busy) close(); }}><KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.shade}>
    <View accessibilityViewIsModal style={styles.modal}><ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>
      <View style={styles.heading}><Text style={styles.title}>풀이 사진 첨부</Text><Pressable accessibilityRole="button" accessibilityLabel="닫기" disabled={busy} onPress={close} style={styles.close}><Text style={styles.title}>×</Text></Pressable></View>
      <Text style={styles.body}>직접 쓴 풀이를 올려 주세요.{`\n`}문제 사진이 아닌, 풀이가 적힌 사진이에요.</Text>
      {asset && <ProblemPhoto uri={asset.uri} />}
      <View style={styles.row}><Button label="사진 선택" disabled={busy} onPress={() => { void select(false); }} /><Button label="사진 촬영" disabled={busy} onPress={() => { void select(true); }} /></View>
      {lines && <View style={{ gap: 12 }}><Text style={styles.title}>읽어온 풀이 확인</Text><Text style={styles.body}>원본과 비교해 확인이 필요한 줄을 고친 뒤 ‘이 줄 사용하기’를 눌러 주세요. 풀이에 쓰지 않을 줄은 제외해 주세요.</Text>
        {lines.map((line, i) => <View key={i} style={{ gap: 4 }}>
          <Text style={styles.body}>{i + 1}번째 줄{line.state === 'uncertain' ? ' · 읽기 확인 필요' : line.state === 'deleted' ? ' · 지운 줄' : ''}</Text>
          <TextInput accessibilityLabel={`${i + 1}번째 인식된 풀이`} multiline value={line.text} editable={!busy} maxLength={10000}
            onChangeText={text => setLines(current => current && current.map((s, n) => n === i ? { ...s, text } : s))} style={styles.input} />
          <View style={styles.row}>
            {line.state !== 'active' && <Pressable accessibilityRole="button" accessibilityLabel={`${i + 1}번째 줄 사용하기`} disabled={busy || !line.text.trim()} style={styles.remove}
              onPress={() => setLines(current => current && current.map((s, n) => n === i && s.text.trim() ? { ...s, state: 'active' } : s))}><Text style={styles.body}>이 줄 사용하기</Text></Pressable>}
            <Pressable accessibilityRole="button" accessibilityLabel={`${i + 1}번째 줄 제외하기`} onPress={() => setLines(current => current && current.filter((_, n) => n !== i))} disabled={busy} style={styles.remove}><Text style={styles.body}>이 줄 제외하기</Text></Pressable>
          </View>
        </View>)}
      </View>}
      {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
      {busy ? <View style={styles.row}><ActivityIndicator color={colors.navy} /><Text style={styles.body}>사진을 처리하고 있어요…</Text></View> : lines ? <Button yellow label="확인한 풀이 추가하기" disabled={!readyLines} onPress={() => { void accept(); }} /> : <Button yellow label="풀이 읽어오기" disabled={!asset} onPress={() => { void recognize(); }} />}
      <Button label="취소" disabled={busy} onPress={close} />
    </ScrollView></View>
  </KeyboardAvoidingView></Modal>;
}
function Button({ label, yellow, disabled, onPress }: { label: string; yellow?: boolean; disabled?: boolean; onPress(): void }) {
  return <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress} style={[styles.button, yellow && { backgroundColor: colors.yellow, borderColor: colors.yellow }, disabled && { opacity: 0.45 }]}><Text style={styles.buttonText}>{label}</Text></Pressable>;
}
const styles = StyleSheet.create({
  shade: { flex: 1, backgroundColor: '#12254C66', justifyContent: 'center', padding: 20 }, modal: { maxHeight: '90%', borderRadius: 22, backgroundColor: colors.white }, content: { padding: 20, gap: 16 },
  heading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }, title: { fontFamily: fonts.bold, color: colors.navy, fontSize: 16 }, close: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  body: { fontFamily: fonts.regular, color: colors.muted, fontSize: 12, lineHeight: 22 }, row: { flexDirection: 'row', gap: 10, alignItems: 'center', flexWrap: 'wrap' },
  button: { minHeight: 46, borderWidth: 1, borderColor: colors.border, borderRadius: 12, paddingHorizontal: 16, justifyContent: 'center', alignItems: 'center' }, buttonText: { fontFamily: fonts.bold, fontSize: 12, color: colors.navy },
  input: { minHeight: 48, borderWidth: 1, borderColor: colors.border, borderRadius: 12, padding: 12, color: colors.text, fontFamily: fonts.regular, fontSize: 14, textAlignVertical: 'top' }, remove: { minHeight: 40, alignSelf: 'flex-end', justifyContent: 'center' }, error: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 22, color: colors.error },
});
