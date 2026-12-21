import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { api, teamBuild, teamSetupRequired } from '../api';
import { TeamConnectionScreen, TeamServerOption } from '../screens/TeamConnectionScreen';
import { accountApi } from '../account/client';
import { accountMessage } from '../account/api';
import { errorMessage, type Profile } from '../api/client';
import { colors, fonts } from '../theme';
type SessionContext = {
    profile: Profile | null;
    setProfile(profile: Profile): void;
    teacherName: string;
    preferencesLoading: boolean;
    preferencesError: string;
    refreshPreferences(): Promise<void>;
    saveTeacher(name: string): Promise<void>;
};
const Context = createContext<SessionContext | null>(null);
export function useSession() {
    const value = useContext(Context);
    if (!value)
        throw new Error('SessionProvider is required');
    return value;
}
export function SessionProvider({ children }: {
    children: ReactNode;
}) {
    if (teamSetupRequired) return <TeamConnectionScreen />;
    return <RestoredSession>{children}</RestoredSession>;
}
function RestoredSession({ children }: { children: ReactNode }) {
    const [editingServer, setEditingServer] = useState(false);
    const [profile, setProfile] = useState<Profile | null>(null);
    const [preferences, setPreferences] = useState<{
        owner?: string;
        name?: string;
        error?: string;
    }>({});
    // 늦게 도착한 조회가 방금 저장한 설정을 덮어쓰지 않도록 최신 요청만 반영
    const prefVersion = useRef(0);
    const refreshPreferences = useCallback(async () => { if (!profile)
        return; const ticket = ++prefVersion.current; try {
        const value = await accountApi.preferences();
        if (ticket === prefVersion.current)
            setPreferences({ owner: profile.user_id, name: value.teacher_name });
    }
    catch (e) {
        if (ticket === prefVersion.current)
            setPreferences({ owner: profile.user_id, error: accountMessage(e) });
    } }, [profile]);
    useEffect(() => {
        if (!profile)
            return;
        let active = true;
        const ticket = ++prefVersion.current;
        accountApi.preferences().then(value => {
            if (active && ticket === prefVersion.current)
                setPreferences({ owner: profile.user_id, name: value.teacher_name });
        }).catch(e => {
            if (active && ticket === prefVersion.current)
                setPreferences({ owner: profile.user_id, error: accountMessage(e) });
        });
        return () => { active = false; };
    }, [profile]);
    const saveTeacher = useCallback(async (name: string) => { if (!profile)
        throw new Error('Login required'); const ticket = ++prefVersion.current; const value = await accountApi.saveTeacher(name); if (ticket === prefVersion.current)
        setPreferences({ owner: profile.user_id, name: value.teacher_name }); }, [profile]);
    const [checking, setChecking] = useState(true);
    const [error, setError] = useState('');
    const restore = useCallback(() => api.restore()
        .then((value) => { setProfile(value); })
        .catch((failure: unknown) => { setError(errorMessage(failure)); })
        .finally(() => { setChecking(false); }), []);
    useEffect(() => { const unsubscribe = api.onInvalidated(() => setProfile(null)); void restore(); return unsubscribe; }, [restore]);
    if (editingServer) return <TeamConnectionScreen onCancel={() => setEditingServer(false)} />;
    if (checking)
        return <View style={styles.center}><ActivityIndicator color={colors.navy}/></View>;
    if (error)
        return <View style={styles.center}><Text style={styles.body}>{error}</Text><Pressable accessibilityRole="button" onPress={() => { setChecking(true); setError(''); void restore(); }} style={styles.retry}><Text style={styles.bold}>다시 연결하기</Text></Pressable>{teamBuild && <TeamServerOption onPress={() => setEditingServer(true)} />}</View>;
    return <Context.Provider value={{ profile, setProfile, teacherName: preferences.owner === profile?.user_id ? preferences.name || '딛고' : '딛고', preferencesLoading: !!profile && preferences.owner !== profile.user_id, preferencesError: preferences.owner === profile?.user_id ? preferences.error || '' : '', refreshPreferences, saveTeacher }}>{children}</Context.Provider>;
}
const styles = StyleSheet.create({
    center: { flex: 1, backgroundColor: colors.background, justifyContent: 'center', alignItems: 'center', padding: 24, gap: 20 },
    body: { fontFamily: fonts.regular, color: colors.text, fontSize: 14, lineHeight: 24 },
    retry: { minHeight: 48, backgroundColor: colors.yellow, paddingHorizontal: 20, borderRadius: 14, justifyContent: 'center' }, bold: { fontFamily: fonts.bold, color: colors.navy },
});
