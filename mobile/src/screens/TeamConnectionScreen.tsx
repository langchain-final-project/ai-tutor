import { useRef, useState } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { reloadAppAsync } from 'expo';
import { apiOrigin, needsTeamConfirmation, saveVerifiedTeam } from '../api';
import { parseTeamConnection } from '../api/teamConnection';
import { Brand } from '../components/Brand';
import { colors, fonts } from '../theme';

export function TeamServerOption({ onPress, disabled }: { onPress(): void; disabled?: boolean }) {
  return <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress} style={styles.option}>
    <Text style={styles.host}>{apiOrigin.slice(8)}</Text>
    <Text style={styles.action}>서버 변경</Text>
  </Pressable>;
}

export function TeamConnectionScreen({ onCancel, beforeChange }: { onCancel?(): void; beforeChange?(): Promise<void> }) {
  const insets = useSafeAreaInsets();
  const [input, setInput] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [sameTeam, setSameTeam] = useState<boolean | null>(null);
  const submitting = useRef(false);
  const candidate = parseTeamConnection(input);
  const chooseTeam = candidate && needsTeamConfirmation(candidate);
  async function connect() {
    if (submitting.current || saved) return;
    if (!candidate) {
      setError('전달받은 주소와 # 뒤의 연결 코드까지 한 번에 붙여 넣어 주세요.');
      return;
    }
    if (chooseTeam && sameTeam === null) {
      setError('기존 팀의 새 주소인지 선택해 주세요.');
      return;
    }
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      try { await beforeChange?.(); }
      catch {
        setError('기기에 저장하지 못한 풀이가 있어요. 풀이를 다시 저장한 뒤 서버를 변경해 주세요.');
        return;
      }
      if (!await saveVerifiedTeam(candidate, sameTeam === true)) {
        setError('서버를 확인하지 못했어요. 인터넷 연결과 팀에서 받은 최신 링크를 확인해 주세요.');
        return;
      }
      setInput('');
      setSaved(true);
      try {
        await reloadAppAsync();
      } catch {
        setError('연결을 저장했어요. 앱을 완전히 종료한 뒤 다시 열어 주세요.');
      }
    } catch {
      setError('연결 정보를 저장하지 못했어요. 기기의 저장 공간을 확인해 주세요.');
    } finally {
      setBusy(false);
      submitting.current = false;
    }
  }

  return <SafeAreaView style={styles.safe} edges={['bottom']}>
    <View style={[styles.header, { height: 70 + insets.top, paddingTop: insets.top }]}>
      <Brand /><Text style={styles.badge}>팀 테스트</Text>
    </View>
    <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
        <Text style={styles.title}>팀 서버 {onCancel ? '변경' : '연결'}</Text>
        <Text style={styles.description}>팀에서 직접 받은 연결 링크를 붙여 넣어 주세요. 서버를 확인한 뒤 이 기기에 저장해요.</Text>
        {onCancel && <Text style={styles.hint}>같은 팀의 새 주소에 연결한 뒤 기존 계정으로 다시 로그인하면 이 기기의 임시 풀이를 이어 쓸 수 있어요.</Text>}
        <View style={styles.panel}>
          <Text style={styles.label}>팀 연결 링크</Text>
          <TextInput testID="team-link" accessibilityLabel="팀 연결 링크" placeholder="링크 전체 붙여넣기" placeholderTextColor={colors.muted}
            style={styles.input} secureTextEntry autoComplete="off" importantForAutofill="no" autoCapitalize="none" autoCorrect={false}
            editable={!busy && !saved} value={input} onChangeText={value => { setInput(value); setSameTeam(null); setError(''); }}
            returnKeyType="go" onSubmitEditing={connect} />
          {candidate && <Text style={styles.preview}>{candidate.origin.slice(8)}</Text>}
          {chooseTeam && <View accessibilityRole="radiogroup">
            <Text style={styles.preview}>연결 코드도 바뀌었어요. 기존 팀에서 받은 새 주소인가요?</Text>
            {[true, false].map(same => <Pressable key={String(same)} accessibilityRole="radio"
              accessibilityState={{ checked: sameTeam === same }} disabled={busy || saved}
              onPress={() => { setSameTeam(same); setError(''); }}
              style={[styles.option, sameTeam === same && styles.selected]}>
              <Text style={styles.action}>{same ? '같은 팀이에요 · 임시 풀이 이어 쓰기' : '다른 팀이에요 · 따로 사용하기'}</Text>
            </Pressable>)}
          </View>}
          {!!error && <Text accessibilityRole="alert" accessibilityLiveRegion="polite" style={styles.error}>{error}</Text>}
          <Pressable testID="team-connect" accessibilityRole="button" accessibilityState={{ disabled: busy || saved, busy }}
            disabled={busy || saved} onPress={connect} style={({ pressed }) => [styles.submit, pressed && styles.pressed]}>
            {busy && <ActivityIndicator color={colors.navy} />}
            <Text style={styles.action}>{saved ? '연결 저장 완료' : busy ? '서버 확인 중' : '확인하고 연결하기'}</Text>
          </Pressable>
          {onCancel && !saved && <Pressable accessibilityRole="button" onPress={onCancel} disabled={busy} style={styles.cancel}>
            <Text style={styles.action}>취소</Text>
          </Pressable>}
        </View>
        <Text style={styles.hint}>링크에는 팀 전용 코드가 들어 있어요. 팀 외부에 공유하지 마세요.</Text>
      </ScrollView>
    </KeyboardAvoidingView>
  </SafeAreaView>;
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.background }, flex: { flex: 1 },
  header: { paddingHorizontal: 24, backgroundColor: colors.navy, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  badge: { backgroundColor: '#EDF2FA', color: colors.navy, fontFamily: fonts.bold, fontSize: 11, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 7 },
  content: { flexGrow: 1, width: '100%', maxWidth: 560, alignSelf: 'center', paddingHorizontal: 24, paddingVertical: 36 },
  title: { fontFamily: fonts.bold, color: colors.text, fontSize: 24, lineHeight: 36 },
  description: { fontFamily: fonts.regular, color: colors.text, fontSize: 14, lineHeight: 24, marginTop: 10 },
  panel: { marginTop: 26, padding: 20, borderRadius: 20, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.white },
  label: { fontFamily: fonts.medium, color: colors.text, fontSize: 13, marginBottom: 10 },
  input: { minHeight: 52, borderWidth: 1, borderColor: colors.border, borderRadius: 14, paddingHorizontal: 14, color: colors.text, fontFamily: fonts.regular, fontSize: 13 },
  error: { marginTop: 10, fontFamily: fonts.regular, color: colors.error, fontSize: 13, lineHeight: 21 },
  preview: { marginTop: 10, fontFamily: fonts.medium, color: colors.text, fontSize: 12, lineHeight: 19 },
  submit: { marginTop: 20, flexDirection: 'row', gap: 10, minHeight: 50, borderRadius: 14, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.yellow },
  cancel: { minHeight: 46, alignItems: 'center', justifyContent: 'center', marginTop: 6 },
  selected: { borderColor: colors.navy, backgroundColor: '#EFF4FB', borderWidth: 2 },
  action: { fontFamily: fonts.bold, fontSize: 14, color: colors.navy }, pressed: { opacity: 0.75 },
  hint: { marginTop: 18, fontFamily: fonts.regular, fontSize: 12, lineHeight: 21, color: colors.muted },
  option: { marginTop: 16, width: '100%', padding: 14, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.white, flexDirection: 'row', alignItems: 'center', gap: 12 },
  host: { flex: 1, fontFamily: fonts.regular, fontSize: 12, lineHeight: 19, color: colors.muted },
});
