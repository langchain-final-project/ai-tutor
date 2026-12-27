import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { ApiError } from '../api/client';
import { colors, fonts } from '../theme';
import { pickPhoto, ProblemPhoto } from './Photo';
import { CameraCaptureModal } from './CameraCaptureModal';
import { ReadableEditor } from './ReadableEditor';
import { questionApi } from './useQuestionFlow';
import { startTiming, useDisplayTiming } from './clientTiming';
import { questionMessage, type PhotoAsset } from './api';
import { newId, reviewedPhotoLines } from './state';
import type { Step } from './types';

type PhotoLines = Step[];
type Props = {
  sessionId: number;
  revision: number;
  close(): void;
  onConflict(): void;
  onDirectEntry(): void;
  apply(sessionId: number, revision: number, lines: PhotoLines): Promise<void>;
};

export function WorkPhotoModal({ sessionId, revision, close, onConflict, onDirectEntry, apply }: Props) {
  const [asset, setAsset] = useState<PhotoAsset | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [photoDraft, setPhotoDraft] = useState<{ revision: number; lines: PhotoLines } | null>(null);
  const lines = photoDraft?.lines;
  const measurePhoto = useDisplayTiming(!!photoDraft);
  const [busy, setBusy] = useState(false); const [error, setError] = useState(''); const lock = useRef(false);
  const [reading, setReading] = useState(false);
  const request = useRef<{ controller: AbortController; timer: ReturnType<typeof setTimeout> } | null>(null);
  const currentRevision = useRef(revision);
  const readyLines = lines && reviewedPhotoLines(lines);
  useLayoutEffect(() => { currentRevision.current = revision; }, [revision]);
  useEffect(() => () => {
    const active = request.current;
    if (!active) return;
    clearTimeout(active.timer);
    request.current = null;
    active.controller.abort();
  }, []);

  function cancelRead(message = '풀이 읽기를 중단했어요. 다시 읽거나 직접 입력할 수 있어요.') {
    const active = request.current;
    if (!active) return;
    clearTimeout(active.timer);
    request.current = null;
    active.controller.abort();
    lock.current = false;
    setBusy(false);
    setReading(false);
    setError(message);
  }
  async function select() {
    if (lock.current) return; lock.current = true; setBusy(true); setError('');
    try { const photo = await pickPhoto(); if (photo) { setAsset(photo); setPhotoDraft(null); } }
    catch (e) { setError(questionMessage(e)); }
    finally { lock.current = false; setBusy(false); }
  }
  async function recognize() {
    if (!asset || lock.current) return; lock.current = true; setBusy(true); setError('');
    const trace = startTiming('work-photo');
    setReading(true);
    const controller = new AbortController();
    const timer = setTimeout(() => cancelRead('풀이 읽기 시간이 초과됐어요. 다시 읽거나 직접 입력해 주세요.'), 135_000);
    request.current = { controller, timer };
    try {
      const result = await questionApi.workPhoto(sessionId, asset, revision, controller.signal);
      if (controller.signal.aborted) return;
      if (revision !== currentRevision.current) throw new ApiError(409, '풀이가 바뀌었어요.');
      trace.step('handwriting');
      measurePhoto(true, trace);
      setPhotoDraft({ revision, lines: result.lines.map(line => ({ ...line, id: newId() })) });
    } catch (failure) {
      if (controller.signal.aborted) return;
      setError(questionMessage(failure));
      if (failure instanceof ApiError && failure.status === 409) onConflict();
    } finally {
      if (request.current?.controller === controller) {
        clearTimeout(timer);
        request.current = null;
        lock.current = false;
        setBusy(false);
        setReading(false);
      }
    }
  }
  async function accept() {
    if (!readyLines || !photoDraft || lock.current) return; lock.current = true; setBusy(true); setError('');
    try { await apply(sessionId, photoDraft.revision, photoDraft.lines); close(); }
    catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) setPhotoDraft(null);
      setError(questionMessage(failure)); lock.current = false; setBusy(false);
    }
  }
  function editLines(update: (previous: PhotoLines) => PhotoLines) {
    setPhotoDraft(previous => previous && { ...previous, lines: update(previous.lines) });
  }
  return <><Modal transparent animationType="fade" onRequestClose={() => { if (reading) cancelRead(); else if (!busy) close(); }}><KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.shade}>
    <View accessibilityViewIsModal style={styles.modal}><ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>
      <View style={styles.heading}><Text style={styles.title}>풀이 사진 첨부</Text><Pressable accessibilityRole="button" accessibilityLabel="닫기" disabled={busy} onPress={close} style={styles.close}><Text style={styles.title}>×</Text></Pressable></View>
      <Text style={styles.body}>직접 쓴 풀이를 올려 주세요.{`\n`}문제 사진이 아닌, 풀이가 적힌 사진이에요.</Text>
      {asset && <ProblemPhoto uri={asset.uri} />}
      <View style={styles.row}><Button label="사진 선택" disabled={busy} onPress={() => { void select(); }} /><Button label="사진 촬영" disabled={busy} onPress={() => setCameraOpen(true)} /></View>
      {lines && <View style={{ gap: 12 }}><Text style={styles.title}>읽어온 풀이 확인</Text><Text style={styles.body}>원본과 비교해 확인이 필요한 줄을 고친 뒤 ‘이 줄 사용하기’를 눌러 주세요. 풀이에 쓰지 않을 줄은 제외해 주세요.</Text>
        {lines.map((line, i) => <View key={line.id} style={{ gap: 4 }}>
          <Text style={styles.body}>{i + 1}번째 줄{line.state === 'uncertain' ? ' · 읽기 확인 필요' : line.state === 'deleted' ? ' · 지운 줄' : ''}</Text>
          <ReadableEditor label={`${i + 1}번째 풀이 수정`} value={line.text} disabled={busy}
            change={text => editLines(current => current.map((s, n) => n === i ? { ...s, text } : s))} />
          <View style={styles.row}>
            {line.state !== 'active' && <Pressable accessibilityRole="button" accessibilityLabel={`${i + 1}번째 줄 사용하기`} disabled={busy || !line.text.trim()} style={styles.remove}
              onPress={() => editLines(current => current.map((s, n) => n === i && s.text.trim() ? { ...s, state: 'active' } : s))}><Text style={styles.body}>이 줄 사용하기</Text></Pressable>}
            {line.state !== 'deleted' && <Pressable accessibilityRole="button" accessibilityLabel={`${i + 1}번째 줄 제외하기`} onPress={() => editLines(current => current.map((s, n) => n === i ? { ...s, state: 'deleted' } : s))} disabled={busy} style={styles.remove}><Text style={styles.body}>이 줄 제외하기</Text></Pressable>}
          </View>
        </View>)}
      </View>}
      {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
      {busy ? <View style={styles.row}><ActivityIndicator color={colors.navy} /><Text style={styles.body}>{reading ? '사진을 처리하고 있어요…' : '처리 상태를 확인하고 있어요…'}</Text></View> : lines ? <Button yellow label="확인한 풀이 추가하기" disabled={!readyLines} onPress={() => { void accept(); }} /> : <Button yellow label={error && asset ? '같은 사진 다시 읽기' : '풀이 읽어오기'} disabled={!asset} onPress={() => { void recognize(); }} />}
      {reading && <Button label="읽기 중단" onPress={() => cancelRead()} />}
      <Button label="직접 입력하기" disabled={busy && !reading} onPress={() => { cancelRead(); onDirectEntry(); }} />
    </ScrollView></View>
  </KeyboardAvoidingView></Modal>
    {cameraOpen && <CameraCaptureModal purpose="work" close={() => setCameraOpen(false)} select={async photo => { setAsset(photo); setPhotoDraft(null); setError(''); }} />}
  </>;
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
