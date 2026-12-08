import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { api } from '../api';
import { ApiError, errorMessage } from '../api/client';
import { Brand } from '../components/Brand';
import { Icon } from '../components/Icon';
import { colors, fonts } from '../theme';

type Field = 'name' | 'email' | 'password' | 'confirmation';
type FieldErrors = Partial<Record<Field, string>>;

function signupMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return '이미 가입된 이메일이에요. 로그인하거나 다른 이메일을 입력해 주세요.';
    if (error.status === 422) {
      const minimum = typeof error.detail === 'string' && /^Password must be at least (\d+) characters$/.exec(error.detail);
      if (minimum) return `비밀번호를 ${minimum[1]}자 이상으로 입력해 주세요.`;
      if (error.detail === 'Passwords do not match') return '비밀번호와 비밀번호 확인이 일치하지 않아요.';
      return '입력한 이름, 이메일, 비밀번호를 다시 확인해 주세요.';
    }
  }
  return errorMessage(error);
}

export function SignupScreen({ onBack, onComplete }: { onBack(): void; onComplete(): void }) {
  const insets = useSafeAreaInsets();
  const [name, setName] = useState(''); const [email, setEmail] = useState('');
  const [password, setPassword] = useState(''); const [confirmation, setConfirmation] = useState('');
  const [showPassword, setShowPassword] = useState(false); const [showConfirmation, setShowConfirmation] = useState(false);
  const [errors, setErrors] = useState<FieldErrors>({}); const [error, setError] = useState('');
  const [busy, setBusy] = useState(false); const [complete, setComplete] = useState(false);
  const nameInput = useRef<ComponentRef<typeof TextInput>>(null); const emailInput = useRef<ComponentRef<typeof TextInput>>(null);
  const passwordInput = useRef<ComponentRef<typeof TextInput>>(null); const confirmationInput = useRef<ComponentRef<typeof TextInput>>(null);
  const submitting = useRef(false); const mounted = useRef(true); const controller = useRef<AbortController | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; controller.current?.abort(); };
  }, []);

  async function submit() {
    if (submitting.current) return;
    const next: FieldErrors = {};
    if (!name.trim() || name.includes('\0')) next.name = '이름을 입력해 주세요.';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) next.email = '올바른 이메일을 입력해 주세요.';
    if (password.length < 8) next.password = '비밀번호를 8자 이상 입력해 주세요.';
    if (!confirmation) next.confirmation = '비밀번호를 한 번 더 입력해 주세요.';
    else if (password !== confirmation) next.confirmation = '비밀번호가 일치하지 않아요.';
    setErrors(next); setError('');
    const first = (['name', 'email', 'password', 'confirmation'] as const).find((field) => next[field]);
    if (first) {
      ({ name: nameInput, email: emailInput, password: passwordInput, confirmation: confirmationInput })[first].current?.focus();
      return;
    }
    submitting.current = true; setBusy(true); controller.current = new AbortController();
    try {
      await api.signUp({ name, email, password, password_confirmation: confirmation }, controller.current.signal);
      if (mounted.current) { setPassword(''); setConfirmation(''); setComplete(true); }
    } catch (failure) {
      if (mounted.current) setError(signupMessage(failure));
    } finally {
      submitting.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  const clearFieldError = (field: Field) => { setErrors((current) => ({ ...current, [field]: undefined })); setError(''); };

  return <SafeAreaView style={styles.safe} edges={['bottom']}>
    <View style={[styles.header, { height: 70 + insets.top, paddingTop: insets.top }]}><Brand /><Text style={styles.badge}>중학 수학</Text></View>
    <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
        {complete ? <View style={styles.success}>
          <View style={styles.successIcon}><Icon name="check" size={30} /></View>
          <Text style={styles.title}>가입을 완료했어요</Text>
          <Text style={styles.description}>딛고와 함께 첫걸음을 시작해 볼까요?</Text>
          <View style={styles.accountCard}><Text style={styles.accountLabel}>로그인 아이디</Text><Text selectable style={styles.accountEmail}>{email.trim().toLowerCase()}</Text></View>
          <Text style={styles.description}>가입한 이메일과 비밀번호로 로그인해 주세요.</Text>
          <Pressable testID="signup-login" accessibilityRole="button" onPress={onComplete} style={styles.primary}><Text style={styles.primaryText}>로그인하기</Text></Pressable>
        </View> : <>
          <Pressable accessibilityRole="button" disabled={busy} onPress={onBack} style={styles.back}><Text style={styles.backText}>← 로그인으로</Text></Pressable>
          <Text style={styles.title}>딛고와 첫걸음을 시작해요</Text>
          <Text style={styles.description}>가입한 이메일이 로그인 아이디가 돼요.</Text>
          <Text style={styles.label}>이름</Text>
          <TextInput ref={nameInput} testID="signup-name" accessibilityLabel="이름" placeholder="이름을 입력해 주세요" placeholderTextColor="#8B92A1"
            style={[styles.input, !!errors.name && styles.invalid]} value={name} onChangeText={(value) => { setName(value); clearFieldError('name'); }}
            autoComplete="name" textContentType="name" editable={!busy} returnKeyType="next" onSubmitEditing={() => emailInput.current?.focus()} />
          {errors.name && <FieldError text={errors.name} />}
          <Text style={styles.label}>아이디(이메일)</Text>
          <TextInput ref={emailInput} testID="signup-email" accessibilityLabel="아이디 이메일" placeholder="이메일을 입력해 주세요" placeholderTextColor="#8B92A1"
            style={[styles.input, !!errors.email && styles.invalid]} value={email} onChangeText={(value) => { setEmail(value); clearFieldError('email'); }}
            autoCapitalize="none" autoCorrect={false} autoComplete="email" textContentType="emailAddress" keyboardType="email-address" editable={!busy}
            returnKeyType="next" onSubmitEditing={() => passwordInput.current?.focus()} />
          {errors.email && <FieldError text={errors.email} />}
          <Text style={styles.label}>비밀번호</Text>
          <View style={[styles.passwordBox, !!errors.password && styles.invalid]}>
            <TextInput ref={passwordInput} testID="signup-password" accessibilityLabel="비밀번호" placeholder="8자 이상 입력해 주세요" placeholderTextColor="#8B92A1"
              style={styles.password} value={password} onChangeText={(value) => { setPassword(value); clearFieldError('password'); }} secureTextEntry={!showPassword}
              autoCapitalize="none" autoCorrect={false} autoComplete="new-password" textContentType="newPassword" maxLength={1024} editable={!busy}
              returnKeyType="next" onSubmitEditing={() => confirmationInput.current?.focus()} />
            <Pressable accessibilityRole="button" accessibilityLabel={showPassword ? '비밀번호 숨기기' : '비밀번호 보기'} onPress={() => setShowPassword(!showPassword)} style={styles.visibility}><Text style={styles.visibilityText}>{showPassword ? '숨기기' : '보기'}</Text></Pressable>
          </View>
          {errors.password && <FieldError text={errors.password} />}
          <Text style={styles.label}>비밀번호 확인</Text>
          <View style={[styles.passwordBox, !!errors.confirmation && styles.invalid]}>
            <TextInput ref={confirmationInput} testID="signup-confirmation" accessibilityLabel="비밀번호 확인" placeholder="비밀번호를 한 번 더 입력해 주세요" placeholderTextColor="#8B92A1"
              style={styles.password} value={confirmation} onChangeText={(value) => { setConfirmation(value); clearFieldError('confirmation'); }} secureTextEntry={!showConfirmation}
              autoCapitalize="none" autoCorrect={false} autoComplete="new-password" textContentType="newPassword" maxLength={1024} editable={!busy} returnKeyType="done" onSubmitEditing={submit} />
            <Pressable accessibilityRole="button" accessibilityLabel={showConfirmation ? '비밀번호 확인 숨기기' : '비밀번호 확인 보기'} onPress={() => setShowConfirmation(!showConfirmation)} style={styles.visibility}><Text style={styles.visibilityText}>{showConfirmation ? '숨기기' : '보기'}</Text></Pressable>
          </View>
          {errors.confirmation && <FieldError text={errors.confirmation} />}
          {!!error && <Text testID="signup-error" accessibilityRole="alert" accessibilityLiveRegion="polite" style={styles.error}>{error}</Text>}
          <Pressable testID="signup-submit" accessibilityRole="button" accessibilityState={{ disabled: busy, busy }} disabled={busy} onPress={submit} style={({ pressed }) => [styles.primary, pressed && { opacity: 0.75 }]}>
            {busy ? <ActivityIndicator color={colors.navy} /> : <Text style={styles.primaryText}>회원가입</Text>}
          </Pressable>
          <View style={styles.loginLink}><Text style={styles.loginHint}>이미 딛고 계정이 있나요?</Text><Pressable accessibilityRole="button" onPress={onBack} disabled={busy} style={styles.back}><Text style={styles.backText}>로그인</Text></Pressable></View>
        </>}
      </ScrollView>
    </KeyboardAvoidingView>
  </SafeAreaView>;
}
function FieldError({ text }: { text: string }) { return <Text accessibilityRole="alert" accessibilityLiveRegion="polite" style={styles.fieldError}>{text}</Text>; }
const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.background }, flex: { flex: 1 },
  header: { paddingHorizontal: 24, backgroundColor: colors.navy, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  badge: { backgroundColor: '#EDF2FA', color: colors.navy, fontFamily: fonts.bold, fontSize: 11, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 7 },
  content: { padding: 24, flexGrow: 1, paddingTop: 10, paddingBottom: 32 },
  back: { minHeight: 44, justifyContent: 'center' }, backText: { color: '#536481', fontFamily: fonts.medium, fontSize: 12 },
  title: { fontFamily: fonts.bold, color: colors.text, fontSize: 23, lineHeight: 35, marginTop: 5, marginBottom: 8 },
  description: { fontFamily: fonts.regular, color: colors.muted, fontSize: 12, lineHeight: 21, marginBottom: 10 },
  label: { fontFamily: fonts.medium, color: colors.text, fontSize: 13, marginBottom: 10, marginTop: 18 },
  input: { minHeight: 52, borderWidth: 1, borderColor: colors.border, borderRadius: 18, paddingHorizontal: 15, backgroundColor: colors.white, color: colors.text, fontFamily: fonts.regular, fontSize: 13 },
  passwordBox: { flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderColor: colors.border, borderRadius: 18, backgroundColor: colors.white },
  password: { flex: 1, minWidth: 0, height: 52, paddingHorizontal: 15, fontFamily: fonts.regular, fontSize: 13, color: colors.text },
  visibility: { minHeight: 48, paddingHorizontal: 14, justifyContent: 'center' }, visibilityText: { fontFamily: fonts.medium, color: colors.text, fontSize: 12 },
  invalid: { borderColor: colors.error }, fieldError: { color: colors.error, fontFamily: fonts.regular, fontSize: 11, lineHeight: 19, marginTop: 6 }, error: { color: colors.error, fontFamily: fonts.regular, fontSize: 12, lineHeight: 21, marginTop: 18 },
  primary: { minHeight: 49, borderRadius: 14, backgroundColor: colors.yellow, alignItems: 'center', justifyContent: 'center', marginTop: 26, width: '100%' }, primaryText: { fontFamily: fonts.bold, fontSize: 14, color: colors.navy },
  loginLink: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 12, marginTop: 8 }, loginHint: { fontFamily: fonts.regular, color: colors.muted, fontSize: 11 },
  success: { paddingTop: 50, gap: 12 }, successIcon: { width: 60, height: 60, borderRadius: 30, backgroundColor: colors.yellow, justifyContent: 'center', alignItems: 'center', marginBottom: 10 },
  accountCard: { padding: 18, borderWidth: 1, borderColor: colors.border, borderRadius: 18, backgroundColor: colors.white, gap: 8, marginVertical: 8 }, accountLabel: { fontFamily: fonts.regular, color: colors.muted, fontSize: 12 }, accountEmail: { fontFamily: fonts.bold, color: colors.text, fontSize: 15 },
});
