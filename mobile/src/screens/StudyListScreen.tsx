import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, AppState, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { router, useFocusEffect } from 'expo-router';
import { StudyHeader } from '../components/StudyHeader';
import { MathText } from '../question/MathText';
import { questionMessage } from '../question/api';
import { useQuestionDraft } from '../question/QuestionProvider';
import { colors, fonts } from '../theme';
import { studyApi } from '../study/client';
import { continueItems, formatStudyDate, todayItems, type StudyItem } from '../study/model';
import type { LearningPath, TutorSnapshot } from '../question/types';

export function StudyListScreen({ kind }: { kind: 'today' | 'continue' }) {
  const { draft, hydrated } = useQuestionDraft();
  const [data, setData] = useState<{ paths: LearningPath[]; sessions: TutorSnapshot[]; limited?: boolean } | null>(null);
  const [error, setError] = useState(''); const [refreshing, setRefreshing] = useState(false);
  const [opening, setOpening] = useState(''); const lock = useRef(false);
  const controller = useRef<AbortController | null>(null); const request = useRef(0);
  const load = useCallback(async (signal?: AbortSignal) => {
    const ticket = ++request.current;
    try { const value = await studyApi.list(signal); if (!signal?.aborted && ticket === request.current) { setData(value); setError(''); } }
    catch (e) { if (!signal?.aborted && ticket === request.current) setError(questionMessage(e)); }
    finally { if (!signal?.aborted && ticket === request.current) setRefreshing(false); }
  }, []);
  useFocusEffect(useCallback(() => {
    const c = new AbortController(); controller.current = c; void load(c.signal);
    const subscription = AppState.addEventListener('change', state => { if (state === 'active') void load(c.signal); });
    return () => { subscription.remove(); c.abort(); if (controller.current === c) controller.current = null; };
  }, [load]));
  const reload = () => { if (lock.current) return; setRefreshing(true); setError(''); void load(controller.current?.signal); };
  async function open(item: StudyItem) {
    if (lock.current || item.disabled) return;
    lock.current = true; setOpening(item.key); setError('');
    const signal = controller.current?.signal;
    try {
      const id = item.pathId ? (await studyApi.openPath(item.pathId, signal)).sessionId : item.sessionId;
      if (signal?.aborted) return;
      router.navigate({ pathname: '/(tabs)/question', params: { ...(id && { session: String(id) }), origin: kind } });
    } catch (e) { if (!signal?.aborted) { setError(questionMessage(e)); } }
    finally { lock.current = false; setOpening(''); }
  }
  const items = data ? kind === 'today' ? todayItems(data.paths) : continueItems(data.paths, data.sessions, hydrated ? draft : undefined) : [];
  const title = kind === 'today' ? '오늘 할 학습' : '이어서 풀기';
  const loading = !data && !error || !hydrated;
  return <View style={styles.page}><StudyHeader title={title} back={() => router.navigate('/(tabs)')} />
    <ScrollView contentContainerStyle={[styles.content, !items.length && styles.grow]} refreshControl={<RefreshControl refreshing={refreshing} onRefresh={reload} tintColor={colors.navy} />}>
      {data?.limited&&<Text style={styles.caption}>서버가 제공하는 최근 100개 기록을 표시해요.</Text>}
      {loading ? <View style={styles.center}><ActivityIndicator color={colors.navy} /><Text style={styles.body}>저장된 학습을 불러오고 있어요…</Text></View> : <>
        {!!error && <View style={styles.errorBox}><Text accessibilityRole="alert" style={styles.error}>{error}</Text><Button label="다시 불러오기" onPress={reload} disabled={!!opening} /></View>}
        {!error && !items.length ? <Empty today={kind === 'today'} /> : !!items.length && <>
          <Text style={styles.eyebrow}>{kind === 'today' ? '오늘의 복습' : '저장된 학습'}</Text>
          <Text style={styles.title}>{kind === 'today' ? '배운 내용을 복습해봅시다' : '풀던 문제를 이어가요'}</Text>
          <Text style={styles.body}>{kind === 'today' ? `복습할 문제 ${items.length}개가 있어요.` : '중단했던 문제와 풀이 단계에서 계속할 수 있어요.'}</Text>
          {items.map((item, index) => <View key={item.key} style={styles.card}>
            <View style={styles.number}><Text style={styles.numberText}>{String(index + 1).padStart(2, '0')}</Text></View>
            <View style={styles.cardHeading}><Text style={styles.cardTitle}>{kind === 'today' ? '오늘 복습할 문제' : item.title}</Text><Text style={[styles.pill, item.overdue && styles.overdue]}>{item.overdue ? '지난 복습' : item.stage}</Text></View>
            {kind === 'today' && <Text style={styles.body}>{item.title}</Text>}
            {!!item.text && <View style={styles.math}><MathText text={item.text} /></View>}
            {item.reviewRound && <View style={styles.rounds}>{[1, 2, 3].map(round => <View key={round} style={[styles.round, round === item.reviewRound && styles.currentRound]}><Text style={styles.roundText}>{round}차{round < item.reviewRound! ? ' 완료' : ''}</Text></View>)}</View>}
            {!!item.dueAt && <Text style={styles.caption}>복습 예정일 · {formatStudyDate(item.dueAt)}</Text>}
            {item.disabled && <Text style={styles.body}>{item.reason}</Text>}
            <Button label={opening === item.key ? '문제를 불러오고 있어요…' : kind === 'today' ? item.sessionId ? '복습 이어서 풀기' : '복습 시작하기' : '이어서 풀기'} disabled={!!opening || item.disabled} onPress={() => { void open(item); }} />
          </View>)}
        </>}
      </>}
    </ScrollView>
  </View>;
}
function Empty({ today }: { today: boolean }) {
  return <View style={styles.empty}><Text style={styles.emptyTitle}>{today ? '복습할 문제가 없어요' : '이어서 풀 문제가 없어요'}</Text><Text style={styles.emptyText}>{today ? '복습할 차례가 되면 여기에서 만나요.' : '새 문제를 질문하고 학습을 시작해 보세요.'}</Text>
    {!today && <Button label="새 문제 질문하기" onPress={() => router.navigate('/(tabs)/question')} />}
    <View accessible={false} importantForAccessibility="no-hide-descendants" style={styles.bars}><View style={[styles.bar, { height: 145, backgroundColor: '#FFF7CC' }]} /><View style={[styles.bar, { height: 190, backgroundColor: '#C7D7F0' }]} /><View style={[styles.bar, { height: 235, backgroundColor: '#E1DCF5' }]} /></View>
  </View>;
}
function Button({ label, onPress, disabled }: { label: string; onPress(): void; disabled?: boolean }) {
  return <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress} style={[styles.button, disabled && { opacity: 0.45 }]}><Text style={styles.buttonText}>{label}</Text></Pressable>;
}
const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: colors.white }, content: { padding: 16, paddingBottom: 32, gap: 14 }, grow: { flexGrow: 1 }, center: { flex: 1, minHeight: 300, alignItems: 'center', justifyContent: 'center', gap: 16 },
  eyebrow: { fontFamily: fonts.bold, color: '#42628C', fontSize: 11, marginTop: 10 }, title: { fontFamily: fonts.bold, color: colors.navy, fontSize: 22, lineHeight: 34 }, body: { fontFamily: fonts.regular, color: colors.muted, fontSize: 12, lineHeight: 23 }, caption: { fontFamily: fonts.regular, fontSize: 11, color: colors.muted, lineHeight: 20 },
  card: { borderRadius: 18, borderWidth: 1, borderColor: colors.border, padding: 18, paddingTop: 36, gap: 14, marginTop: 5 }, number: { position: 'absolute', top: 0, left: 23, height: 28, minWidth: 31, backgroundColor: colors.navy, borderBottomLeftRadius: 6, borderBottomRightRadius: 6, alignItems: 'center', justifyContent: 'center' }, numberText: { fontFamily: fonts.medium, fontSize: 11, color: colors.white }, cardHeading: { flexDirection: 'row', gap: 8, alignItems: 'center', flexWrap: 'wrap' }, cardTitle: { flex: 1, fontFamily: fonts.bold, fontSize: 15, lineHeight: 25, color: colors.navy },
  pill: { backgroundColor: '#F1EEFC', paddingVertical: 5, paddingHorizontal: 10, borderRadius: 14, fontFamily: fonts.medium, color: colors.navy, fontSize: 10, overflow: 'hidden' }, overdue: { backgroundColor: '#FFF1E7', color: '#93572D' }, math: { backgroundColor: '#EFF3F9', borderRadius: 14, padding: 16 }, rounds: { flexDirection: 'row', gap: 12 }, round: { flex: 1, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: colors.border, borderRadius: 20, minHeight: 32 }, currentRound: { backgroundColor: '#FFF9DB', borderColor: '#F5EBC0' }, roundText: { fontFamily: fonts.medium, color: colors.navy, fontSize: 11 },
  button: { minHeight: 46, borderRadius: 16, paddingHorizontal: 18, paddingVertical: 12, backgroundColor: colors.yellow, alignItems: 'center', justifyContent: 'center' }, buttonText: { fontFamily: fonts.bold, fontSize: 12, color: colors.navy, lineHeight: 22 }, errorBox: { backgroundColor: '#FFF1F3', borderRadius: 16, padding: 16, gap: 12 }, error: { fontFamily: fonts.regular, color: colors.error, fontSize: 12, lineHeight: 22 },
  empty: { flex: 1, minHeight: 500, alignItems: 'center', paddingTop: 115, gap: 14, paddingBottom: 270 }, emptyTitle: { fontFamily: fonts.bold, color: colors.navy, fontSize: 17 }, emptyText: { fontFamily: fonts.regular, color: colors.muted, fontSize: 12, textAlign: 'center', lineHeight: 23 }, bars: { position: 'absolute', bottom: -16, right: 4, flexDirection: 'row', alignItems: 'flex-end', gap: 31 }, bar: { width: 31, borderTopLeftRadius: 4, borderTopRightRadius: 4 },
});
