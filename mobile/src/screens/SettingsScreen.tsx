import AsyncStorage from '@react-native-async-storage/async-storage';
import { useRef, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { router } from 'expo-router';
import { api, apiOrigin } from '../api';
import { useSession } from '../auth/SessionProvider';
import { StudyHeader } from '../components/StudyHeader';
import { Action, Field, ResultModal, a } from '../account/components';
import { accountApi } from '../account/client';
import { accountMessage } from '../account/api';
import { accountStorageKeys } from '../account/storage';
import { colors } from '../theme';
export function SettingsScreen() {
    const { profile, teacherName, preferencesLoading, preferencesError, refreshPreferences, saveTeacher } = useSession();
    const [busy, setBusy] = useState(false), [error, setError] = useState(''), [withdrawing, setWithdrawing] = useState(false), [password, setPassword] = useState('');
    const lock = useRef(false);
    async function logout() { if (lock.current)
        return; lock.current = true; setBusy(true); setError(''); try {
        await api.logout();
        router.replace('/login');
    }
    catch (e) {
        setError(accountMessage(e));
    }
    finally {
        lock.current = false;
        setBusy(false);
    } }
    async function withdraw() { if (lock.current || !password)
        return; lock.current = true; setBusy(true); setError(''); try {
        const user = profile?.user_id;
        await accountApi.withdraw(password);
        setPassword('');
        let notice = 'withdrawn';
        if (user) {
            try {
                await AsyncStorage.multiRemove(accountStorageKeys(await AsyncStorage.getAllKeys(), apiOrigin, user));
            }
            catch {
                notice = 'withdrawn-storage';
            }
        }
        router.replace({ pathname: '/login', params: { notice } });
    }
    catch (e) {
        setError(accountMessage(e));
    }
    finally {
        lock.current = false;
        setBusy(false);
    } }
    if (!profile)
        return null;
    return <View style={a.page}><StudyHeader title="설정" back={() => router.back()}/><ScrollView contentContainerStyle={a.content}><Text style={a.h2}>설정</Text><View style={a.card}><View><Text style={a.caption}>가입한 이메일</Text><Text selectable style={a.h3}>{profile.email}</Text></View><View style={a.line}/>
 {preferencesError ? <><Text style={a.error}>{preferencesError}</Text><Action outline title="이름 설정 다시 불러오기" onPress={() => { void refreshPreferences(); }}/></> : <TeacherField key={`${profile.user_id}:${teacherName}`} value={teacherName} loading={preferencesLoading} save={saveTeacher}/>}
 <View style={a.line}/>{[{ title: '비밀번호 변경', path: '/(tabs)/account-password' }, { title: '문의하기', path: '/(tabs)/account-inquiry' }].map(item => <Pressable accessibilityRole="button" disabled={busy} key={item.path} onPress={() => router.push(item.path as '/(tabs)/account-password')} style={[a.row, { minHeight: 46 }]}><Text style={a.label}>{item.title}</Text><Text style={a.label}>→</Text></Pressable>)}
 <Pressable accessibilityRole="button" disabled={busy} onPress={() => { void logout(); }} style={[a.row, { minHeight: 46 }]}><Text style={a.label}>로그아웃</Text><Text style={a.label}>→</Text></Pressable><Pressable accessibilityRole="button" disabled={busy} onPress={() => { setError(''); setPassword(''); setWithdrawing(true); }} style={[a.row, { minHeight: 46 }]}><Text style={[a.label, { color: colors.error }]}>회원 탈퇴</Text><Text style={[a.label, { color: colors.error }]}>→</Text></Pressable>
 {!!error && !withdrawing && <Text accessibilityRole="alert" style={a.error}>{error}</Text>}</View></ScrollView>
 <ResultModal closeLabel="취소" closeYellow disabledClose={busy} title="정말 탈퇴하시겠어요?" visible={withdrawing} close={() => { if (!busy) {
        setWithdrawing(false);
        setPassword('');
        setError('');
    } }}><Text style={a.body}>탈퇴하면 이 계정으로 더 이상 로그인할 수 없어요.</Text><Text style={a.caption}>계정을 확인하기 위해 현재 비밀번호를 입력해 주세요.</Text><Field label="현재 비밀번호" password value={password} onChangeText={setPassword} editable={!busy} maxLength={1024} autoComplete="current-password"/><Text style={a.error}>{error}</Text><Action outline danger title="탈퇴하기" disabled={!password} busy={busy} onPress={() => { void withdraw(); }}/></ResultModal>
 </View>;
}
function TeacherField({ value, loading, save }: {
    value: string;
    loading: boolean;
    save(value: string): Promise<void>;
}) {
    const [name, setName] = useState(value), [error, setError] = useState(''), [busy, setBusy] = useState(false), [saved, setSaved] = useState(false);
    const lock = useRef(false);
    async function submit() { if (lock.current || name.trim() === value)
        return; if (!name.trim() || name.trim().length > 20 || /[\x00-\x1F\x7F]/.test(name)) {
        setError('선생님 이름을 1~20자로 입력해 주세요.');
        return;
    } lock.current = true; setBusy(true); setError(''); try {
        await save(name.trim());
        setSaved(true);
    }
    catch (e) {
        setError(accountMessage(e));
    }
    finally {
        lock.current = false;
        setBusy(false);
    } }
    return <View style={{ gap: 10 }}><Field label="나의 AI 선생님 이름" value={name} onChangeText={v => { setName(v); setSaved(false); }} onEndEditing={() => { void submit(); }} maxLength={20} editable={!busy && !loading}/><Text style={a.caption}>변경하면 질문과 풀이 화면에 적용돼요.</Text>{(name.trim() !== value || busy) && <Action title="이름 저장" busy={busy} disabled={loading} onPress={() => { void submit(); }}/>}{saved && <Text style={a.success}>저장했어요.</Text>}{!!error && <Text accessibilityRole="alert" style={a.error}>{error}</Text>}</View>;
}
