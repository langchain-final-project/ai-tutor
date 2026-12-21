import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, Alert, Keyboard, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSession } from '../auth/SessionProvider';
import { AppHeader } from '../components/AppHeader';
import { LevelPageHeading, levelStyles } from './presentation';
import { Button, Dropdown, ui } from '../learning/components';
import { readablePlainText } from '../question/math-html';
import { MathText } from '../question/MathText';
import { newId } from '../question/state';
import { colors, fonts } from '../theme';
import { levelApi, levelError, type LevelConcept, type LevelItem, type LevelRound } from './api';
import { ConceptDetails } from './ConceptDetails';
import { openLevelPractice } from './LevelHistory';
import { LevelImage } from './LevelImage';
import { useLevelOverview } from './useLevelOverview';
import { useLevelRound } from './useLevelRound';
import { remediationTargets, levelJudgements, pendingAnswerHelp } from '../../../frontend/src/level-remediation';

function openHistory() {
  router.navigate({ pathname: '/(tabs)/learning', params: { view: 'level-test' } });
}

export function LevelTestScreen() {
  const { round, from } = useLocalSearchParams<{ round?: string; from?: string }>();
  const owner = useSession().profile?.user_id;
  const focused = useRef(false);
  useFocusEffect(useCallback(() => {
    focused.current = true;
    return () => { focused.current = false; };
  }, []));
  if (!owner) return null;
  const back = () => {
    if (from === 'learning') openHistory();
    else router.navigate('/(tabs)');
  };
  const open = (id: string) => { if (focused.current) router.setParams({ round: id }); };
  return round ? <RoundScreen key={`${owner}:${round}`} id={round} open={open} back={back} />
    : <StartScreen key={owner} open={open} back={back} />;
}

function StartScreen({ open, back }: { open(id: string): void; back(): void }) {
  const { data, error, loading, refresh } = useLevelOverview();
  const [selection, setSelection] = useState('');
  const [starting, setStarting] = useState(false);
  const [failure, setFailure] = useState('');
  const request = useRef<{ unitId: string; id: string } | null>(null);
  const lock = useRef(false);
  const available = data?.scope_options.filter(option => option.available) ?? [];
  const selected = available.find(option => option.id === (selection || data?.current_unit_id));
  const savedUnavailable = !selection && data?.scope_options.some(option =>
    option.id === data.current_unit_id && !option.available);
  const active = data?.active_round;

  async function start() {
    if (!selected || lock.current) return;
    lock.current = true;
    setStarting(true);
    setFailure('');
    // 같은 단원의 시작 요청을 재시도할 때 중복 출제를 막도록 요청 ID 유지
    if (request.current?.unitId !== selected.id) request.current = { unitId: selected.id, id: newId() };
    try { open((await levelApi.start(selected.id, request.current.id)).id); }
    catch (failure) { setFailure(levelError(failure)); }
    finally { lock.current = false; setStarting(false); }
  }

  return <View style={ui.page}>
    <AppHeader />
    <ScrollView contentContainerStyle={[ui.content, styles.content]}>
      <LevelPageHeading title="레벨 테스트" back={back} history={openHistory} />
      <View style={styles.intro}>
        <Text style={ui.caption}>중학 수학</Text>
        <Text accessibilityRole="header" style={styles.introTitle}>배운 범위에서 지금 실력을 확인해요</Text>
        <Text style={styles.introBody}>10문제에 답하고, 제출 후 정답과 풀이를 확인해요.</Text>
      </View>
      {!!error && <LoadError message={error} retry={refresh} />}
      {!data && !error && loading && <ActivityIndicator accessibilityLabel="레벨테스트 불러오는 중" color={colors.navy} />}
      {active ? <View style={ui.card}>
        <Text accessibilityRole="header" style={ui.h3}>{active.number}회차 이어 풀기</Text>
        <Text style={ui.body}>{active.scope_label}</Text>
        <Text style={ui.caption}>{active.answered_count}/10문제 입력했어요.</Text>
        <Button text="이어서 풀기" onPress={() => open(active.id)} />
      </View> : data && <View style={ui.card}>
        <Text accessibilityRole="header" style={ui.h3}>현재 배우는 대단원</Text>
        {available.length ? <>
          <Dropdown label="현재 대단원 선택" value={selected?.id ?? ''}
            options={available.map(option => ({ value: option.id, label: `중${option.grade} · ${option.semester}학기  ${option.label}` }))}
            onChange={value => { setFailure(''); setSelection(value); }} />
          <Text style={ui.caption}>{selected ? `중1 첫 대단원부터 ${selected.label}까지 출제해요.`
            : savedUnavailable ? '저장한 대단원에서 새 문항을 준비하고 있어요. 다른 대단원을 선택할 수 있어요.'
            : '지금 배우는 대단원까지 포함해요.'}</Text>
          <Button text={starting ? '시험지 준비 중…' : '레벨테스트 시작 →'} disabled={!selected || starting} onPress={() => { void start(); }} />
        </> : <Text style={ui.body}>출제할 문항을 준비하고 있어요. 잠시 후 다시 확인해 주세요.</Text>}
        {!!failure && <Text accessibilityRole="alert" style={ui.error}>{failure}</Text>}
      </View>}
    </ScrollView>
  </View>;
}

function LoadError({ message, retry }: { message: string; retry(): void }) {
  return <View style={ui.card}>
    <Text accessibilityRole="alert" style={ui.error}>{message}</Text>
    <Button text="다시 불러오기" plain onPress={retry} />
  </View>;
}

function RoundScreen({ id, open, back }: { id: string; open(id: string): void; back(): void }) {
  const flow = useLevelRound(id);
  const [position, setPosition] = useState<number | null>(null);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const { round } = flow;
  const items = round?.items ?? [];
  const firstBlank = items.findIndex(item => !item.answer.trim());
  const current = position ?? Math.max(0, firstBlank);
  const item = items[current];
  const missing = items.flatMap((entry, index) => entry.answer.trim() ? [] : [index + 1]);
  const remaining = missing.length;
  const changedAt = items.findIndex(entry => entry.id === flow.changed?.id);

  function move(index: number) {
    Keyboard.dismiss();
    setPosition(index);
    void flow.flush();
    scroll.current?.scrollTo({ y: 0, animated: false });
  }

  function finish() {
    Keyboard.dismiss();
    if (!remaining) {
      Alert.alert('답안을 제출할까요?', '제출 후에는 답을 바꿀 수 없어요.', [
        { text: '다시 확인', style: 'cancel' }, { text: '제출하기', onPress: () => { void flow.submit(); } },
      ]);
      return;
    }
    Alert.alert('아직 답하지 않은 문항이 있어요', `${missing.join('번, ')}번을 확인해 주세요. 미응답 ${remaining}문항은 오답에 포함돼요.`, [
      { text: `${firstBlank + 1}번으로 이동`, onPress: () => move(firstBlank) },
      { text: '계속 풀기', style: 'cancel' }, { text: '그대로 제출', onPress: () => { void flow.submit(); } },
    ]);
  }

  async function leave() {
    // 화면을 닫기 전 대기 중인 답안을 저장하고 실패 시 이탈 여부 재확인
    if (await flow.flush()) { back(); return; }
    Alert.alert('저장되지 않은 답이 있어요', '나가면 이 기기에서 아직 저장하지 못한 답은 이어서 볼 수 없어요.', [
      { text: '계속 풀기', style: 'cancel' }, { text: '나가기', onPress: back },
    ]);
  }

  return <KeyboardAvoidingView style={ui.page} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <AppHeader />
    {!round ? <ScrollView contentContainerStyle={[ui.content, styles.content]}>
      <LevelPageHeading title="레벨 테스트" back={back} />
      {flow.error ? <LoadError message={flow.error} retry={flow.reload} /> : <ActivityIndicator accessibilityLabel="문항 불러오는 중" color={colors.navy} />}
    </ScrollView> : round.state === 'submitted' ? <RoundResult round={round} back={back} busy={flow.busy} error={flow.error} next={async () => {
      const followup = await flow.next();
      if (followup) open(followup.id);
    }} /> : item && <>
      <ScrollView ref={scroll} contentContainerStyle={[ui.content, styles.content]} keyboardShouldPersistTaps="handled">
        <LevelPageHeading title="레벨 테스트" back={() => { void leave(); }} />
        <View style={styles.roundHeading}>
          <View style={styles.flex}>
            <Text accessibilityRole="header" style={ui.h3}>{round.number}회차</Text>
            <Text style={ui.body}>{round.scope_label}</Text>
          </View>
          <View style={styles.progressArea}>
            <Text style={styles.progressLabel}>{items.length - remaining} / {items.length} 답변</Text>
            <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: items.length, now: items.length - remaining }} style={styles.progressTrack}>
              <View style={[styles.progressFill, { width: `${items.length ? (items.length - remaining) / items.length * 100 : 0}%` }]} />
            </View>
          </View>
        </View>
        <View style={styles.navigation}>
          <Text style={ui.caption}>문항 이동</Text>
          <View style={styles.grid}>{items.map((entry, index) => <Pressable accessibilityRole="button"
            accessibilityLabel={`${index + 1}번 문제, ${entry.answer.trim() ? '입력함' : '미입력'}`}
            accessibilityState={{ selected: index === current, disabled: flow.busy }} disabled={flow.busy}
            key={entry.id} onPress={() => move(index)}
            style={[styles.number, !!entry.answer.trim() && styles.entered, index === current && styles.selected]}>
            <Text style={[styles.numberText, index === current && styles.selectedText]}>{index + 1}</Text>
          </Pressable>)}</View>
        </View>
        <View style={ui.card}>
          <View style={ui.row}>
            <Text accessibilityRole="header" style={ui.h3}>{current + 1}번 문제</Text>
            <Text style={ui.caption}>{current + 1} / {items.length}</Text>
          </View>
          <MathText key={`question-${item.id}`} text={item.question_text} />
          {item.image_url && <LevelImage key={item.image_url} path={item.image_url} />}
          <Text style={ui.h3}>내 답</Text>
          <TextInput key={`answer-${item.id}`} accessibilityLabel={`${current + 1}번 문제의 최종 답`} style={styles.input}
            maxLength={1000} value={item.answer} editable={!flow.busy} onChangeText={answer => {
              setPosition(current);
              flow.edit(item.id, answer);
            }} autoCapitalize="none" autoCorrect={false} placeholder="답을 입력해 주세요" placeholderTextColor={colors.muted} />
          <Text accessibilityLiveRegion="polite" style={ui.caption}>{flow.saveState === 'saving' ? '저장 중…' : flow.saveState === 'saved' ? '답안 저장 완료' : ''}</Text>
          {flow.saveState === 'failed' && <>
            <Text accessibilityRole="alert" style={ui.error}>답안이 저장되지 않았어요. 연결을 확인하고 다시 저장해 주세요.</Text>
            <Button text="다시 저장" plain onPress={() => { void flow.flush(); }} />
          </>}
          {flow.saveState === 'conflict' && flow.changed && changedAt >= 0 && <View style={ui.evidence}>
            <Text accessibilityRole="alert" style={ui.h3}>다른 기기에서 {changedAt + 1}번 답이 바뀌었어요.</Text>
            <Text style={ui.caption}>이 기기</Text>
            <MathText text={items[changedAt].answer.trim() || '미응답'} />
            <Text style={ui.caption}>다른 기기에서 저장한 답</Text>
            <MathText text={flow.changed.answer.trim() || '미응답'} />
            <Button text="이 기기 답 유지" plain onPress={flow.keepLocalAnswer} />
            <Button text="저장된 답 사용" onPress={flow.restore} />
          </View>}
          {!!flow.error && <Text accessibilityRole="alert" style={ui.error}>{flow.error}</Text>}
          <View style={styles.questionActions}>
            <Button text="이전 문제" plain disabled={current === 0 || flow.busy} onPress={() => move(current - 1)} />
            <Button text="다음 문제" plain disabled={current >= items.length - 1 || flow.busy} onPress={() => move(current + 1)} />
          </View>
        </View>
        <View style={styles.submitArea}>
          <Button text={flow.busy ? '제출 중…' : '전체 제출'} disabled={flow.busy || flow.saveState === 'conflict'} onPress={finish} />
        </View>
      </ScrollView>
    </>}
  </KeyboardAvoidingView>;
}

function RoundResult({ round, error, busy, back, next }: { round: LevelRound; error: string; busy: boolean; back(): void; next(): Promise<void> }) {
  const [wrongOnly, setWrongOnly] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [concept, setConcept] = useState<LevelConcept | null>(null);
  const { remediation, score } = round;
  const [tab, setTab] = useState<'concepts' | 'questions'>(remediation?.concepts.length || remediation?.types?.length ? 'concepts' : 'questions');
  const targets = remediation ? remediationTargets(remediation) : [];
  const resultItems = round.items.map((item, index) => ({ item, index })).filter(({ item }) =>
    !wrongOnly || item.judgement === 'incorrect' || item.judgement === 'unanswered');

  return <>
    <ScrollView contentContainerStyle={[ui.content, styles.content]}>
      <LevelPageHeading title="레벨 테스트" back={back} />
      <View style={[ui.card, styles.summary]}>
        <View style={ui.row}>
          <View style={styles.flex}>
            <Text style={ui.caption}>{round.scope_label}</Text>
            <Text accessibilityRole="header" style={ui.h3}>{round.number}회차 테스트 결과</Text>
          </View>
          {score && <View style={styles.scoreRow}>
            <Text style={styles.score}>{score.correct}</Text><Text style={ui.caption}>/ {score.total} 정답</Text>
          </View>}
        </View>
        {score && <>
          <Text style={ui.caption}>정답 {score.correct} · 오답 {score.incorrect} · 오답 중 미응답 {score.unanswered} · {levelJudgements.pending} {score.pending}</Text>
        </>}
        <View style={styles.nextAction}><Button text={busy ? '다음 회차 준비 중…' : '다음 10문제 →'} disabled={busy} onPress={() => { void next(); }} /></View>
        {!!error && <Text accessibilityRole="alert" style={ui.error}>{error}</Text>}
      </View>
      <View style={styles.tabs} accessibilityRole="tablist">
        {([{ id: 'concepts', label: '개념별 보충 학습' }, { id: 'questions', label: '문항별 풀이' }] as const).map(entry =>
          <Pressable key={entry.id} accessibilityRole="tab" accessibilityState={{ selected: tab === entry.id }}
            onPress={() => setTab(entry.id)} style={[styles.tab, tab === entry.id && styles.activeTab]}>
            <Text style={[styles.tabText, tab === entry.id && styles.activeTabText]}>{entry.label}</Text>
          </Pressable>)}
      </View>
      {tab === 'concepts' ? <>
        {!targets.length && <View style={ui.card}><Text style={ui.body}>현재 보충할 개념이 없어요. 문항별 풀이에서 결과를 확인해 주세요.</Text></View>}
        {targets.map(entry => {
          const lesson = entry.status === 'unavailable' && round.items.flatMap(item => item.concepts ?? [])
            .find(card => entry.relatedIds.includes(card.concept_id));
          return <View key={entry.type_code ?? entry.concept_id} style={[ui.card, styles.conceptCard]}>
          <View style={styles.flex}>
            <Text style={styles.conceptTitle}>{readablePlainText(entry.title)}</Text>
            <Text style={ui.caption}>{entry.status === 'practiced' ? '연습 완료' : entry.status === 'unavailable' ? '문항 준비 중' : '보충할 개념'}</Text>
            {entry.answered > 0 && <Text style={ui.caption}>{entry.answered}문제 연습</Text>}
            {lesson && <Button text="개념과 예제 보기" plain onPress={() => setConcept(lesson)} />}
          </View>
          {remediation && entry.status !== 'practiced' && <Pressable accessibilityRole="button" accessibilityLabel={`${readablePlainText(entry.title)} ${entry.status === 'unavailable' ? '문항 다시 확인하기' : '추천 문제 풀기'}`}
            onPress={() => openLevelPractice(remediation.assessment_id, entry.concept_id, entry.type_code)} style={styles.practiceButton}>
            <Text style={styles.practiceText}>{entry.status === 'unavailable' ? '문항 확인' : '추천 문제 풀기'} →</Text>
          </Pressable>}
        </View>;
        })}
      </> : <>
        <View style={styles.filter}>
          <View style={styles.flex}><Button plain={wrongOnly} text="전체 문제" onPress={() => setWrongOnly(false)} /></View>
          <View style={styles.flex}><Button plain={!wrongOnly} text="오답 복습" onPress={() => setWrongOnly(true)} /></View>
        </View>
        {!resultItems.length && <View style={ui.card}><Text style={ui.body}>복습할 오답이 없어요.</Text></View>}
        {resultItems.map(({ item, index }) => <View key={item.id} style={ui.card}>
          <Pressable accessibilityRole="button" accessibilityState={{ expanded: expanded === item.id }}
            style={[ui.row, styles.resultHeader]} onPress={() => setExpanded(previous => previous === item.id ? null : item.id)}>
            <View style={styles.flex}><Text style={styles.conceptTitle}>{index + 1}번 {readablePlainText(item.type_name ?? '')}</Text></View>
            <Text style={styles.status}>{item.judgement ? levelJudgements[item.judgement] : '해설 보기'}</Text>
            <Text style={ui.link}>{expanded === item.id ? '⌃' : '›'}</Text>
          </Pressable>
          {expanded === item.id && <ResultItem item={item} openConcept={setConcept} />}
        </View>)}
      </>}
      <Pressable accessibilityRole="button" style={styles.historyLink} onPress={openHistory}>
        <Text style={ui.link}>테스트 결과 목록으로 →</Text>
      </Pressable>
    </ScrollView>
    <ConceptDetails concept={concept} close={() => setConcept(null)} />
  </>;
}

function ResultItem({ item, openConcept }: { item: LevelItem; openConcept(concept: LevelConcept): void }) {
  return <>
    <MathText text={item.question_text} />
    {!!item.image_url && <LevelImage key={item.image_url} path={item.image_url} />}
    <View style={ui.evidence}>
      <MathText text={`**내 답**  ${item.answer.trim() || '미응답'}\n**정답**  ${item.expected_answer ?? '정답 확인 중'}`} />
    </View>
    {item.judgement === 'pending' && <Text style={ui.caption}>{pendingAnswerHelp}</Text>}
    <Text accessibilityRole="header" style={ui.h3}>전체 풀이</Text>
    {item.solution_steps?.length ? <MathText text={item.solution_steps} />
      : <Text style={ui.caption}>확인할 수 있는 풀이가 없어요.</Text>}
    {!!item.concepts?.length && <>
      <Text accessibilityRole="header" style={ui.h3}>개념·예제 보기</Text>
      {item.concepts.map(concept => <Button key={concept.concept_id} plain text={readablePlainText(concept.title)} onPress={() => openConcept(concept)} />)}
    </>}
  </>;
}

const styles = StyleSheet.create({
  content: levelStyles.content,
  intro: { gap: 6, paddingHorizontal: 4, paddingVertical: 8 },
  introTitle: { fontFamily: fonts.bold, fontSize: 18, lineHeight: 29, color: colors.navy },
  introBody: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 23, color: colors.muted },
  roundHeading: { flexDirection: 'row', alignItems: 'center', gap: 16, paddingHorizontal: 4 },
  progressArea: { width: '32%', gap: 8 },
  progressLabel: { fontFamily: fonts.bold, fontSize: 13, color: colors.navy, textAlign: 'right' },
  progressTrack: { height: 5, borderRadius: 5, backgroundColor: colors.border, overflow: 'hidden' },
  progressFill: { height: '100%', borderRadius: 5, backgroundColor: colors.navy },
  navigation: { gap: 8 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', rowGap: 8 },
  number: { width: '18.5%', minHeight: 44, borderRadius: 10, borderWidth: 1, borderColor: colors.border,
    alignItems: 'center', justifyContent: 'center', backgroundColor: colors.white },
  entered: { backgroundColor: colors.paleYellow, borderColor: colors.yellow },
  selected: { backgroundColor: colors.navy, borderColor: colors.navy },
  numberText: { fontFamily: fonts.bold, color: colors.navy, fontSize: 14 },
  selectedText: { color: colors.white },
  input: { minHeight: 48, borderWidth: 1, borderColor: colors.border, borderRadius: 12, paddingHorizontal: 12,
    fontSize: 16, fontFamily: fonts.medium, color: colors.text, backgroundColor: colors.white },
  questionActions: { flexDirection: 'row', justifyContent: 'space-between', gap: 12, paddingTop: 4 },
  submitArea: { paddingTop: 8 },
  summary: { backgroundColor: colors.background, gap: 16, padding: 20 },
  scoreRow: { flexDirection: 'row', alignItems: 'baseline', gap: 4 },
  score: { fontFamily: fonts.bold, fontSize: 38, lineHeight: 52, color: colors.navy },
  nextAction: { alignSelf: 'flex-start' },
  tabs: { flexDirection: 'row', borderBottomWidth: 1, borderBottomColor: colors.border },
  tab: { flex: 1, minHeight: 50, justifyContent: 'center', alignItems: 'center', borderBottomWidth: 3, borderBottomColor: 'transparent', paddingHorizontal: 4 },
  activeTab: { borderBottomColor: colors.navy },
  tabText: { fontFamily: fonts.regular, fontSize: 14, color: colors.navy },
  activeTabText: { fontFamily: fonts.bold },
  conceptCard: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 16 },
  conceptTitle: { fontFamily: fonts.bold, fontSize: 14, lineHeight: 23, color: colors.navy },
  practiceButton: { borderWidth: 1, borderColor: colors.border, borderRadius: 11, minHeight: 44, paddingHorizontal: 12, alignItems: 'center', justifyContent: 'center' },
  practiceText: { fontFamily: fonts.bold, color: colors.navy, fontSize: 12 },
  historyLink: { minHeight: 48, justifyContent: 'center', alignItems: 'center', marginTop: 4 },
  status: { backgroundColor: colors.paleYellow, color: colors.navy, borderRadius: 6, paddingHorizontal: 6, paddingVertical: 4, fontFamily: fonts.medium, fontSize: 10 },
  filter: { flexDirection: 'row', gap: 8 },
  flex: { flex: 1, minWidth: 0 },
  resultHeader: { minHeight: 44 },
});
