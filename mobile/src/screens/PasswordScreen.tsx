import { useRef, useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, Text, View } from 'react-native';
import { router } from 'expo-router';
import { StudyHeader } from '../components/StudyHeader';
import { Action, Field, a } from '../account/components';
import { accountApi } from '../account/client';
import { accountMessage, passwordError } from '../account/api';
export function PasswordScreen() {
    const [current, setCurrent] = useState(''), [password, setPassword] = useState(''), [confirmation, setConfirmation] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('');
    const lock = useRef(false);
    async function submit() { if (lock.current)
        return; const problem = passwordError(password, confirmation); if (!current || problem) {
        setError(problem || '현재 비밀번호를 입력해 주세요.');
        return;
    } lock.current = true; setBusy(true); setError(''); try {
        await accountApi.changePassword(current, password, confirmation);
        setCurrent('');
        setPassword('');
        setConfirmation('');
        router.replace({ pathname: '/login', params: { notice: 'password-changed' } });
    }
    catch (e) {
        setError(accountMessage(e));
    }
    finally {
        lock.current = false;
        setBusy(false);
    } }
    return <KeyboardAvoidingView style={a.page} behavior={Platform.OS === 'ios' ? 'padding' : undefined}><StudyHeader title="비밀번호 변경" back={() => router.replace('/(tabs)/settings')}/><ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={a.content}><Text style={a.h2}>비밀번호 변경</Text><View style={a.card}><Field label="현재 비밀번호" password value={current} onChangeText={setCurrent} editable={!busy} maxLength={1024} autoComplete="current-password"/><Field label="새 비밀번호" password value={password} onChangeText={setPassword} editable={!busy} maxLength={1024} autoComplete="new-password"/><Text style={a.caption}>8자 이상으로 입력해 주세요.</Text><Field label="새 비밀번호 확인" password value={confirmation} onChangeText={setConfirmation} editable={!busy} maxLength={1024} autoComplete="new-password"/>{!!error && <Text accessibilityRole="alert" style={a.error}>{error}</Text>}<Action title="비밀번호 변경" busy={busy} onPress={() => { void submit(); }}/><Action outline title="취소" disabled={busy} onPress={() => router.replace('/(tabs)/settings')}/><Text style={a.caption}>변경 후 새 비밀번호로 다시 로그인해 주세요.</Text></View></ScrollView></KeyboardAvoidingView>;
}
