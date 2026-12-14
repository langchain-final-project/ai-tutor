import { useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { router } from 'expo-router';
import { api, teamBuild } from '../api';
import { TeamConnectionScreen, TeamServerOption } from './TeamConnectionScreen';
import { errorMessage, type Profile } from '../api/client';
import { Brand } from '../components/Brand';
import { Icon } from '../components/Icon';
import { colors, fonts } from '../theme';

export function LoginScreen({ onLogin, registrationComplete = false, notice }: { notice?: string; onLogin(profile: Profile): void; registrationComplete?: boolean }) {
  const notices: Record<string, string> = {
    'password-changed': '비밀번호를 변경했어요. 새 비밀번호로 로그인해 주세요.',
    withdrawn: '회원 탈퇴가 완료됐어요.',
    'withdrawn-storage': '회원 탈퇴는 완료됐어요. 기기 저장 공간 문제로 일부 임시 기록은 남아 있을 수 있어요.',
  };
  const message = notice ? notices[notice] : '';
  const insets = useSafeAreaInsets();
  const [email, setEmail] = useState(''); const [password, setPassword] = useState('');
  const [visible, setVisible] = useState(false); const [remember, setRemember] = useState(false);
  const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  const passwordInput = useRef<ComponentRef<typeof TextInput>>(null); const submitting = useRef(false);
  const [editingServer, setEditingServer] = useState(false);
  if (editingServer) return <TeamConnectionScreen onCancel={() => setEditingServer(false)} />;
  async function submit() {
    if (submitting.current) return;
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) { setError('올바른 이메일을 입력해 주세요.'); return; }
    if (!password) { setError('비밀번호를 입력해 주세요.'); return; }
    submitting.current = true; setBusy(true); setError('');
    try { const profile = await api.login(email, password, remember); setPassword(''); onLogin(profile); }
    catch (failure) { setError(errorMessage(failure)); }
    finally { submitting.current = false; setBusy(false); }
  }

  return <SafeAreaView style={styles.safe} edges={['bottom']}>
    <View style={[styles.header, { height: 70 + insets.top, paddingTop: insets.top }]}><Brand /><Text style={styles.badge}>중학 수학</Text></View>
    <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
        <Text style={styles.title}>다시 만나 반가워요</Text>
        {!!message && <Text accessibilityLiveRegion="polite" style={styles.success}>{message}</Text>}
        {registrationComplete && <Text accessibilityLiveRegion="polite" style={styles.success}>회원가입이 완료됐어요. 가입한 계정으로 로그인해 주세요.</Text>}
        <Text style={styles.label}>아이디(이메일)</Text>
        <TextInput testID="login-email" accessibilityLabel="아이디 이메일" placeholder="이메일을 입력해 주세요" placeholderTextColor="#8B92A1" style={styles.input}
          value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false}
          autoComplete="email" textContentType="username" returnKeyType="next" editable={!busy} onSubmitEditing={() => passwordInput.current?.focus()} />
        <Text style={[styles.label, styles.passwordLabel]}>비밀번호</Text>
        <View style={styles.passwordBox}>
          <TextInput ref={passwordInput} testID="login-password" accessibilityLabel="비밀번호" placeholder="비밀번호를 입력해 주세요" placeholderTextColor="#8B92A1"
            style={styles.password} value={password} onChangeText={setPassword} secureTextEntry={!visible} autoCapitalize="none" autoCorrect={false}
            autoComplete="current-password" textContentType="password" returnKeyType="go" editable={!busy} onSubmitEditing={submit} />
          <Pressable onPress={() => setVisible(!visible)} accessibilityRole="button" accessibilityLabel={visible ? '비밀번호 숨기기' : '비밀번호 보기'} hitSlop={8} style={styles.visibility}>
            <Text style={styles.small}>{visible ? '숨기기' : '보기'}</Text>
          </Pressable>
        </View>
        <Pressable onPress={() => setRemember(!remember)} disabled={busy} accessibilityRole="checkbox" accessibilityState={{ checked: remember }} style={styles.remember}>
          <View style={[styles.checkbox, remember && styles.checked]}>{remember && <Icon name="check" size={14} />}</View><Text style={styles.rememberText}>로그인 상태 유지</Text>
        </Pressable>
        {!!error && <Text testID="login-error" accessibilityRole="alert" accessibilityLiveRegion="polite" style={styles.error}>{error}</Text>}
        <Pressable testID="login-submit" accessibilityRole="button" accessibilityState={{ disabled: busy, busy }} disabled={busy} onPress={submit} style={({ pressed }) => [styles.submit, pressed && styles.pressed]}>
          {busy ? <ActivityIndicator color={colors.navy} /> : <Text style={styles.submitText}>로그인</Text>}
        </Pressable>
        <View style={styles.recovery}><Pressable onPress={() => router.push({pathname:'/account-recovery',params:{kind:'id'}})} style={styles.link}><Text style={styles.linkText}>아이디 찾기</Text></Pressable>
          <View style={styles.separator} /><Pressable onPress={() => router.push({pathname:'/account-recovery',params:{kind:'password'}})} style={styles.link}><Text style={styles.linkText}>비밀번호 찾기</Text></Pressable></View>
        <View style={styles.signup}><Text style={styles.signupHint}>아직 딛고 계정이 없나요?</Text><Pressable onPress={() => router.push('/signup')} style={styles.link}><Text style={styles.signupText}>회원가입</Text></Pressable></View>
        {teamBuild && <TeamServerOption disabled={busy} onPress={() => setEditingServer(true)} />}
      </ScrollView>
    </KeyboardAvoidingView>
  </SafeAreaView>;
}
const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.background }, flex: { flex: 1 },
  header: { height: 70, paddingHorizontal: 24, backgroundColor: colors.navy, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  badge: { backgroundColor: '#EDF2FA', color: colors.navy, fontFamily: fonts.bold, fontSize: 11, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 7 },
  content: { padding: 24, flexGrow: 1 }, title: { fontFamily: fonts.bold, color: colors.text, fontSize: 24, lineHeight: 36, marginBottom: 28 },
  label: { fontFamily: fonts.medium, color: colors.text, fontSize: 13, marginBottom: 10 },
  input: { height: 52, borderWidth: 1, borderColor: colors.border, borderRadius: 18, paddingHorizontal: 15, backgroundColor: colors.white, color: colors.text, fontFamily: fonts.regular, fontSize: 13 },
  passwordLabel: { marginTop: 20 }, passwordBox: { flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderColor: colors.border, borderRadius: 18, backgroundColor: colors.white },
  password: { flex: 1, minWidth: 0, height: 52, paddingHorizontal: 15, fontFamily: fonts.regular, fontSize: 13, color: colors.text },
  visibility: { minHeight: 48, paddingHorizontal: 14, justifyContent: 'center' }, small: { fontFamily: fonts.medium, color: colors.text, fontSize: 12 },
  remember: { flexDirection: 'row', alignItems: 'center', minHeight: 46, gap: 10, marginTop: 5 }, checkbox: { width: 16, height: 16, borderWidth: 1, borderColor: '#8993A7', borderRadius: 2, alignItems: 'center', justifyContent: 'center' },
  checked: { backgroundColor: colors.yellow, borderColor: colors.yellow }, rememberText: { color: '#7D8594', fontFamily: fonts.regular, fontSize: 13 },
  submit: { minHeight: 49, borderRadius: 14, backgroundColor: colors.yellow, alignItems: 'center', justifyContent: 'center' }, submitText: { fontFamily: fonts.bold, fontSize: 14, color: colors.navy }, pressed: { opacity: 0.75 },
  success: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 21, color: colors.navy, backgroundColor: '#FFF9D9', padding: 14, borderRadius: 12, marginBottom: 20 },
  error: { fontFamily: fonts.regular, color: colors.error, fontSize: 12, lineHeight: 20, marginBottom: 12 },
  recovery: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', marginTop: 8, gap: 14 }, link: { minHeight: 44, justifyContent: 'center' }, linkText: { color: '#536481', fontFamily: fonts.regular, fontSize: 12 },
  separator: { width: 1, height: 12, backgroundColor: '#D8DFED' }, signup: { flexDirection: 'row', justifyContent: 'center', gap: 12, alignItems: 'center' }, signupHint: { fontFamily: fonts.regular, fontSize: 11, color: '#7D8594' }, signupText: { fontFamily: fonts.medium, fontSize: 12, color: '#536481' },
});
