import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, AppState, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { studyApi } from '../study/client';
import { questionedTypes } from '../learning/model';
import { errorMessage } from '../api/client';
import { Icon, type IconName } from '../components/Icon';
import { BookWriting } from '../components/BookWriting';
import { colors, fonts } from '../theme';
import type { LearningPath, TutorSnapshot as TutorRecord } from '../question/types';
import { useQuestionDraft } from '../question/QuestionProvider';
import { todayItems, continueItems } from '../study/model';

export function HomeScreen({ open }: { open(screen: string): void }) {
  const { draft, hydrated } = useQuestionDraft();
  const [records, setRecords] = useState<TutorRecord[]>([]); const [paths, setPaths] = useState<LearningPath[]>([]);
  const [loading, setLoading] = useState(true); const [error, setError] = useState(''); const [limited,setLimited]=useState(false);const latest=useRef(0);const current=useRef<AbortController|null>(null);
  const load = useCallback(async (signal?: AbortSignal) => {
    const ticket=++latest.current;
    try { const data=await studyApi.list(signal);if(!signal?.aborted&&ticket===latest.current){setRecords(data.sessions);setPaths(data.paths);setLimited(data.limited);setError('');} }
    catch(failure){if(!signal?.aborted&&ticket===latest.current)setError(errorMessage(failure));}
    finally{if(!signal?.aborted&&ticket===latest.current)setLoading(false);}
  }, []);
  const reload = () => { setLoading(true); setError(''); void load(current.current?.signal); };
  useFocusEffect(useCallback(() => { const controller = new AbortController();current.current=controller;void load(controller.signal);const subscription=AppState.addEventListener('change',state=>{if(state==='active')void load(controller.signal);});return()=>{subscription.remove();controller.abort();}; },[load]));
  const unfinished = continueItems(paths, records, hydrated ? draft : undefined).length;
  const reviewCount = todayItems(paths).length;
  const frequent=questionedTypes(records).slice(0,3);
  return <ScrollView testID="home-scroll" contentContainerStyle={styles.content} refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} tintColor={colors.navy} />}>
    {limited&&<Text style={styles.emptyText}>서버가 제공하는 최근 100개 기록을 표시해요.</Text>}
    <Text style={styles.title}>오늘은 무엇을 풀어볼까요?</Text>
    <View style={styles.problemCard}>
      <Text style={styles.problemTitle}>문제 풀기</Text>
      <View style={styles.problemSpace}><BookWriting /></View>
      <Pressable accessibilityRole="button" onPress={() => open('질문하기')} style={styles.problemButton}><Text style={styles.problemButtonText}>사진 선택 · 수식 입력</Text></Pressable>
    </View>
    <View style={styles.divider} />
    <Shortcut title="오늘 할 학습" icon="calendar" yellow onPress={() => open('오늘 할 학습')} subtitle={!loading && !error && reviewCount > 0 ? `복습 ${reviewCount}개` : undefined} />
    <Shortcut title="이어서 풀기" icon="question" onPress={() => open('이어서 풀기')} subtitle={!loading && !error && unfinished > 0 ? `${unfinished}개` : undefined} />
    <Shortcut title="단원 연습하기" icon="book" onPress={() => open('단원 연습')} />
    <Shortcut title="레벨 테스트" icon="note" onPress={() => open('레벨 테스트')} />
    {/* 다시 표시할 때는 이 영역의 hiddenFrequency 스타일만 해제한다. */}
    <View style={styles.hiddenFrequency}>
    <View style={styles.frequencyTitle}><Icon name="question" size={19} /><Text style={styles.sectionTitle}>자주 질문한 유형</Text></View>
    <View style={styles.frequencyCard}>
      {loading ? <ActivityIndicator color={colors.navy} style={styles.loading} /> : error ? <View style={styles.empty}><Text accessibilityLiveRegion="polite" style={styles.error}>{error}</Text><Pressable accessibilityRole="button" onPress={reload} style={styles.retry}><Text style={styles.retryText}>다시 불러오기</Text></Pressable></View>
      : frequent.length ? frequent.map((entry, index) => <View key={entry.code} style={[styles.frequencyRow, index > 0 && styles.rowBorder]}><Text style={styles.rank}>{index + 1}</Text><Text style={styles.typeName}>{entry.title}</Text><Text style={styles.count}>{entry.count}문제</Text></View>)
      : <View style={styles.empty}><Text style={styles.emptyTitle}>아직 질문한 문제가 없어요</Text><Text style={styles.emptyText}>첫 문제를 질문하면 여기에 유형이 쌓여요.</Text></View>}
    </View>
    </View>
  </ScrollView>;
}
function Shortcut({ title, icon, yellow, subtitle, onPress }: { title: string; icon: IconName; yellow?: boolean; subtitle?: string; onPress(): void }) {
  return <Pressable accessibilityRole="button" onPress={onPress} style={({ pressed }) => [styles.shortcut, yellow && styles.yellowShortcut, pressed && { opacity: 0.7 }]}>
    <View style={[styles.shortcutIcon, yellow && { backgroundColor: '#FFF5C4' }]}><Icon name={icon} size={20} /></View>
    <Text style={styles.shortcutText}>{title}</Text>{subtitle && <Text style={styles.shortcutSubtitle}>{subtitle}</Text>}<Icon name="arrow" size={20} />
  </Pressable>;
}
const styles = StyleSheet.create({
  hiddenFrequency: { display: 'none' },
  content: { padding: 16, paddingBottom: 32, backgroundColor: colors.white, flexGrow: 1 },
  title: { fontFamily: fonts.bold, fontSize: 20, lineHeight: 31, color: colors.text, marginTop: 8, marginBottom: 24 },
  problemCard: { backgroundColor: colors.background, borderWidth: 1, borderColor: colors.border, borderRadius: 20, padding: 20, minHeight: 210 },
  problemTitle: { fontFamily: fonts.bold, color: colors.text, fontSize: 21 }, problemSpace: { flex: 1, minHeight: 140, alignItems: 'center', justifyContent: 'center' },
  problemButton: { alignSelf: 'flex-end', borderRadius: 22, backgroundColor: colors.yellow, paddingHorizontal: 23, minHeight: 40, justifyContent: 'center' }, problemButtonText: { fontFamily: fonts.bold, fontSize: 12, color: colors.navy },
  divider: { borderBottomWidth: 1, borderStyle: 'dashed', borderColor: '#B6BDD0', marginVertical: 40 },
  shortcut: { flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 50, paddingHorizontal: 12, paddingVertical: 7, borderWidth: 1, borderColor: '#E8E7F4', borderRadius: 16, backgroundColor: colors.background, marginBottom: 12 },
  yellowShortcut: { backgroundColor: colors.paleYellow, borderColor: '#F4EAC3' }, shortcutIcon: { backgroundColor: colors.lavender, padding: 5, borderRadius: 10 },
  shortcutText: { fontFamily: fonts.bold, color: colors.text, fontSize: 13, flex: 1 }, shortcutSubtitle: { fontFamily: fonts.regular, fontSize: 11, color: colors.muted },
  frequencyTitle: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 23, marginBottom: 12 }, sectionTitle: { fontFamily: fonts.bold, fontSize: 14, color: colors.text },
  frequencyCard: { backgroundColor: colors.white, borderWidth: 1, borderColor: colors.border, borderRadius: 20, paddingHorizontal: 18 },
  frequencyRow: { flexDirection: 'row', alignItems: 'center', minHeight: 55, gap: 14 }, rowBorder: { borderTopWidth: 1, borderColor: '#EFF1F7' },
  rank: { fontFamily: fonts.medium, fontSize: 12, backgroundColor: colors.paleYellow, color: colors.navy, width: 23, textAlign: 'center', paddingVertical: 3 },
  typeName: { flex: 1, fontFamily: fonts.bold, color: colors.text, fontSize: 12 }, count: { fontFamily: fonts.regular, fontSize: 11, color: colors.muted },
  empty: { paddingVertical: 24, gap: 7 }, emptyTitle: { fontFamily: fonts.medium, fontSize: 13, color: colors.text }, emptyText: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 20, color: colors.muted },
  error: { fontFamily: fonts.regular, fontSize: 12, color: colors.error, lineHeight: 20 }, retry: { alignSelf: 'flex-start', minHeight: 44, justifyContent: 'center' }, retryText: { fontFamily: fonts.bold, color: colors.navy, fontSize: 12 }, loading: { margin: 30 },
});
