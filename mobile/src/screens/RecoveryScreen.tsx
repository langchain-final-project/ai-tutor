import { useEffect, useRef, useState } from 'react';
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { StudyHeader } from '../components/StudyHeader';
import { Action, Field, ResultModal, a } from '../account/components';
import { accountApi } from '../account/client';
import { accountMessage, passwordError } from '../account/api';
export function RecoveryScreen() { const { kind } = useLocalSearchParams<{
    kind?: string;
}>(); return <Recovery key={kind === 'password' ? 'password' : 'id'} passwordMode={kind === 'password'}/>; }
function Recovery({ passwordMode }: {
    passwordMode: boolean;
}) {
    const [email, setEmail] = useState(''), [code, setCode] = useState(''), [password, setPassword] = useState(''), [confirmation, setConfirmation] = useState(''), [step, setStep] = useState<'email' | 'verify' | 'reset' | 'done'>('email'), [result, setResult] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false), [challenge, setChallenge] = useState(''), [grant, setGrant] = useState(''), [resendAt, setResendAt] = useState(0), [expiresAt, setExpiresAt] = useState(0), [clock, setClock] = useState(() => Date.now());
    const lock = useRef(false);
    useEffect(() => { if (step !== 'verify')
        return; const timer = setInterval(() => setClock(Date.now()), 1000); return () => clearInterval(timer); }, [step]);
    const wait = Math.max(0, Math.ceil((resendAt - clock) / 1000));
    const left = Math.max(0, Math.ceil((expiresAt - clock) / 1000));
    async function perform(task: () => Promise<void>) { if (lock.current)
        return; lock.current = true; setBusy(true); setError(''); try {
        await task();
    }
    catch (e) {
        setError(accountMessage(e));
    }
    finally {
        lock.current = false;
        setBusy(false);
    } }
    const send = () => perform(async () => { if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
        setError('올바른 이메일을 입력해 주세요.');
        return;
    } const response = await accountApi.requestReset(email); const now = Date.now(); setChallenge(response.challenge_id); setCode(''); setGrant(''); setClock(now); setResendAt(now + response.resend_after * 1000); setExpiresAt(now + response.expires_in * 1000); setStep('verify'); });
    const lookup = () => perform(async () => { if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
        setError('올바른 이메일을 입력해 주세요.');
        return;
    } setResult((await accountApi.findId(email)).email); });
    const verify = () => perform(async () => { if (!/^\d{6}$/.test(code)) {
        setError('이메일로 받은 인증번호 6자리를 입력해 주세요.');
        return;
    } const value = await accountApi.verify(challenge, code); setGrant(value.reset_token); setCode(''); setStep('reset'); });
    const reset = () => perform(async () => { const problem = passwordError(password, confirmation); if (problem) {
        setError(problem);
        return;
    } await accountApi.reset(grant, password, confirmation); setGrant(''); setPassword(''); setConfirmation(''); setChallenge(''); setStep('done'); });
    function back() { if (step === 'verify' || step === 'reset') {
        setCode('');
        setGrant('');
        setChallenge('');
        setPassword('');
        setConfirmation('');
        setError('');
        setStep('email');
    }
    else
        router.back(); }
    const login = () => router.replace('/login');
    return <KeyboardAvoidingView style={[a.page, a.recovery]} behavior={Platform.OS === 'ios' ? 'padding' : undefined}><StudyHeader title={passwordMode ? step === 'reset' ? '비밀번호 재설정' : '비밀번호 찾기' : '아이디 찾기'} back={back}/><ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={a.content}>
   <Text style={a.h2}>{step === 'done' ? '비밀번호를 변경했어요' : !passwordMode ? '아이디를 확인해요' : step === 'reset' ? '새 비밀번호를 입력해 주세요' : step === 'verify' ? '이메일 인증' : '비밀번호 재설정'}</Text>
   <Text style={a.caption}>{step === 'done' ? '새 비밀번호로 다시 로그인해 주세요.' : !passwordMode ? '회원가입할 때 입력한 이메일을 알려 주세요. 로그인에 사용하는 아이디를 안내해 드려요.' : step === 'reset' ? '앞으로 로그인할 때 사용할 비밀번호예요.' : '가입한 이메일을 확인하고 인증번호로 비밀번호를 재설정할 수 있어요.'}</Text>
   {step === 'email' && <View style={a.card}><Field label={passwordMode ? '가입 아이디' : '가입 이메일'} value={email} onChangeText={setEmail} editable={!busy} keyboardType="email-address" autoComplete="email" maxLength={254} placeholder="이메일 주소를 입력해 주세요"/><Text style={a.caption}>회원가입할 때 사용한 이메일을 입력해 주세요.</Text><Action title={passwordMode ? '인증번호 받기' : '아이디 확인'} busy={busy} onPress={() => { void (passwordMode ? send() : lookup()); }}/>{passwordMode && <Text style={a.caption}>등록된 이메일인 경우 인증번호를 보내드려요.</Text>}</View>}
   {step === 'verify' && <View style={a.card}><Text style={a.body}>등록된 이메일이라면 인증번호가 발송되었어요.</Text><Text selectable style={a.label}>{email.trim()}</Text><Field label="인증번호" value={code} onChangeText={setCode} editable={!busy} keyboardType="number-pad" autoComplete="one-time-code" textContentType="oneTimeCode" maxLength={6} placeholder="6자리 인증번호"/><Text style={a.caption}>{left ? `남은 시간 ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` : '인증번호가 만료되었어요. 다시 받아 주세요.'}</Text><Action title="인증번호 확인" busy={busy} disabled={!left} onPress={() => { void verify(); }}/><Action outline title={wait ? `${wait}초 후 다시 받기` : '인증번호 다시 받기'} disabled={!!wait || busy} onPress={() => { void send(); }}/><Text style={a.caption}>다시 발송하면 이전 인증번호는 사용할 수 없어요.</Text></View>}
   {step === 'reset' && <View style={a.card}><Field label="새 비밀번호" password value={password} onChangeText={setPassword} editable={!busy} maxLength={1024} autoComplete="new-password"/><Text style={a.caption}>8자 이상으로 입력해 주세요.</Text><Field label="새 비밀번호 확인" password value={confirmation} onChangeText={setConfirmation} editable={!busy} maxLength={1024} autoComplete="new-password"/><Action title="비밀번호 재설정" busy={busy} onPress={() => { void reset(); }}/></View>}
   {step === 'done' && <View style={a.card}><Text style={a.body}>비밀번호 재설정이 완료되었어요.</Text><Action title="로그인하기" onPress={login}/></View>}
   {!!error && <Text accessibilityRole="alert" style={a.error}>{error === 'email' ? '올바른 이메일을 입력해 주세요.' : error}</Text>}
   {step !== 'done' && <Action outline title="로그인으로 돌아가기" disabled={busy} onPress={login}/>}
   <View style={{ alignItems: 'center', gap: 8 }}>{!passwordMode && <Pressable accessibilityRole="button" onPress={() => router.replace({ pathname: '/account-recovery', params: { kind: 'password' } })} style={{ minHeight: 44, justifyContent: 'center' }}><Text style={a.link}>비밀번호 찾기</Text></Pressable>}<Text style={a.caption}>가입 이메일이 기억나지 않으면 관리자에게 가입 정보를 확인해 주세요.</Text></View>
 </ScrollView><ResultModal title="아이디를 확인했어요" visible={!!result} close={() => setResult('')} action={{ title: '로그인하기', onPress: () => { setResult(''); login(); } }}><Text style={a.body}>아래 이메일로 로그인해 주세요.</Text><View style={a.math}><Text style={a.caption}>아이디(이메일)</Text><Text selectable style={a.h3}>{result}</Text></View></ResultModal></KeyboardAvoidingView>;
}
