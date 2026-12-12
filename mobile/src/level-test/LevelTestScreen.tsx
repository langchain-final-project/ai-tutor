import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, Alert, Keyboard, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useSession } from '../auth/SessionProvider';
import { StudyHeader } from '../components/StudyHeader';
import { Button, Dropdown, ui } from '../learning/components';
import { MathText } from '../question/MathText';
import { newId } from '../question/state';
import { colors, fonts } from '../theme';
import { levelApi, levelError, type LevelConcept, type LevelItem, type LevelRound } from './api';
import { ConceptDetails } from './ConceptDetails';
import { openLevelPractice } from './LevelHistory';
import { LevelImage } from './LevelImage';
import { useLevelOverview } from './useLevelOverview';
import { useLevelRound } from './useLevelRound';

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
    if (from === 'learning') router.navigate({ pathname: '/(tabs)/learning', params: { view: 'level-test' } });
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
    if (request.current?.unitId !== selected.id) request.current = { unitId: selected.id, id: newId() };
    try { open((await levelApi.start(selected.id, request.current.id)).id); }
    catch (failure) { setFailure(levelError(failure)); }
    finally { lock.current = false; setStarting(false); }
  }

  return <View style={ui.page}>
    <StudyHeader title="레벨테스트" back={back} />
    <ScrollView contentContainerStyle={[ui.content, styles.content]}>
      <View style={[ui.card, styles.intro]}>
        <Text accessibilityRole="header" style={styles.introTitle}>지금까지 배운 수학을 확인해요</Text>
        <Text style={styles.introBody}>선택한 대단원까지 10문제를 풀고, 전체 해설과 관련 개념을 확인할 수 있어요.</Text>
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
          <Button text={starting ? '시험지 준비 중…' : '10문제 시작하기'} disabled={!selected || starting} onPress={() => { void start(); }} />
        </> : <Text style={ui.body}>출제할 문항을 준비하고 있어요. 잠시 후 다시 확인해 주세요.</Text>}
        {!!failure && <Text accessibilityRole="alert" style={ui.error}>{failure}</Text>}
      </View>}
      {!!data?.results.length && <Button plain text="지난 테스트 결과 보기" onPress={() => router.navigate({ pathname: '/(tabs)/learning', params: { view: 'level-test' } })} />}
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
  const safe = useSafeAreaInsets();
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const { round } = flow;
  const items = round?.items ?? [];
  const firstBlank = items.findIndex(item => !item.answer.trim());
  const current = position ?? Math.max(0, firstBlank);
  const item = items[current];
  const remaining = items.filter(entry => !entry.answer.trim()).length;

  function move(index: number) {
    Keyboard.dismiss();
    setPosition(index);
    void flow.flush();
    scroll.current?.scrollTo({ y: 0, animated: false });
  }

  function finish() {
    Keyboard.dismiss();
    if (!remaining) { void flow.submit(); return; }
    Alert.alert('빈 답이 있어요', `빈 답 ${remaining}개는 미응답으로 표시되고 오답에 포함돼요.`, [
      { text: '계속 풀기', style: 'cancel' }, { text: '그대로 제출', onPress: () => { void flow.submit(); } },
    ]);
  }

  async function leave() {
    if (await flow.flush()) { back(); return; }
    Alert.alert('저장되지 않은 답이 있어요', '나가면 이 기기에서 아직 저장하지 못한 답은 이어서 볼 수 없어요.', [
      { text: '계속 풀기', style: 'cancel' }, { text: '나가기', onPress: back },
    ]);
  }

  return <KeyboardAvoidingView style={ui.page} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <StudyHeader title={round?.state === 'submitted' ? '테스트 결과' : '레벨테스트'} back={() => { void leave(); }} />
    {!round ? <ScrollView contentContainerStyle={[ui.content, styles.content]}>
      {flow.error ? <LoadError message={flow.error} retry={flow.reload} /> : <ActivityIndicator accessibilityLabel="문항 불러오는 중" color={colors.navy} />}
    </ScrollView> : round.state === 'submitted' ? <RoundResult round={round} busy={flow.busy} error={flow.error} next={async () => {
      const followup = await flow.next();
      if (followup) open(followup.id);
    }} /> : item && <>
      <ScrollView ref={scroll} contentContainerStyle={[ui.content, styles.content]} keyboardShouldPersistTaps="handled">
        <View style={ui.card}>
          <Text accessibilityRole="header" style={ui.h3}>{round.number}회차 · {round.scope_label}</Text>
          <Text style={ui.caption}>{items.length - remaining}/{items.length}문제 답안 입력</Text>
          <View style={styles.grid}>{items.map((entry, index) => <Pressable accessibilityRole="button"
            accessibilityLabel={`${index + 1}번 문제, ${entry.answer.trim() ? '입력함' : '미입력'}`}
            accessibilityState={{ selected: index === current, disabled: flow.busy }} disabled={flow.busy}
            key={entry.id} onPress={() => move(index)}
            style={[styles.number, !!entry.answer.trim() && styles.entered, index === current && styles.selected]}>
            <Text style={[styles.numberText, index === current && styles.selectedText]}>{index + 1}</Text>
          </Pressable>)}</View>
        </View>
        <View style={ui.card}>
          <Text accessibilityRole="header" style={ui.h2}>{current + 1}번 문제</Text>
          <MathText key={`question-${item.id}`} text={item.question_text} />
          {item.image_url && <LevelImage key={item.image_url} path={item.image_url} />}
          <Text style={ui.h3}>최종 답</Text>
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
          {flow.saveState === 'conflict' && <>
            <Text accessibilityRole="alert" style={ui.error}>다른 기기에서 답이 바뀌었어요. 그 답을 불러온 뒤 확인해 주세요.</Text>
            <Button text="다른 기기에 저장된 답 불러오기" plain onPress={flow.restore} />
          </>}
          {!!flow.error && <Text accessibilityRole="alert" style={ui.error}>{flow.error}</Text>}
        </View>
      </ScrollView>
      <View style={[styles.footer, { paddingBottom: Math.max(10, safe.bottom) }]}>
        <Button text="이전" plain disabled={current === 0 || flow.busy} onPress={() => move(current - 1)} />
        {current < items.length - 1 && <Button text="다음" plain disabled={flow.busy} onPress={() => move(current + 1)} />}
        <View style={styles.flex}><Button text={flow.busy ? '제출 중…' : '전체 제출'} disabled={flow.busy} onPress={finish} /></View>
      </View>
    </>}
  </KeyboardAvoidingView>;
}

const judgements = { correct: '정답', incorrect: '오답', unanswered: '미응답', pending: '판정 보류' };

function RoundResult({ round, error, busy, next }: { round: LevelRound; error: string; busy: boolean; next(): Promise<void> }) {
  const [wrongOnly, setWrongOnly] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [concept, setConcept] = useState<LevelConcept | null>(null);
  const safe = useSafeAreaInsets();
  const { remediation, score } = round;
  const targets = remediation?.types?.map(type => ({concept_id: '', title: type.name,
    type_code: type.code, status: type.completed ? 'practiced' : 'needs_practice', answered: type.answered,
    completed_type_count: type.completed ? 1 : 0, type_codes: [type.code]}))
    ?? remediation?.concepts.map(concept => ({...concept, type_code: undefined})) ?? [];
  const resultItems = round.items.map((item, index) => ({ item, index })).filter(({ item }) =>
    !wrongOnly || item.judgement === 'incorrect' || item.judgement === 'unanswered');

  return <>
    <ScrollView contentContainerStyle={[ui.content, styles.content]}>
      <View style={[ui.card, styles.intro]}>
        <Text style={styles.introBody}>{round.number}회차 · {round.scope_label}</Text>
        <Text accessibilityRole="header" style={styles.introTitle}>{score ? `${score.total}문제 중 ${score.correct}문제 정답` : '제출을 완료했어요'}</Text>
        {score && <Text style={styles.introBody}>오답 {score.incorrect} · 미응답 {score.unanswered} (오답에 포함) · 판정 보류 {score.pending}</Text>}
      </View>
      {!!remediation?.concepts.length && <View style={ui.card}>
        <Text accessibilityRole="header" style={ui.h3}>틀린 유형 연습</Text>
        {targets.map(entry => <View key={entry.type_code ?? entry.concept_id} style={styles.remediation}>
          <Text style={ui.h3}>{entry.title}</Text>
          {entry.status === 'unavailable'
            ? <Text style={ui.caption}>연습 문항을 준비하고 있어요.</Text>
            : <Text style={ui.caption}>{entry.answered}문제 풀이 · {entry.completed_type_count}/{entry.type_codes.length}개 유형 완료</Text>}
          {entry.status !== 'practiced' && <Button plain text={entry.status === 'unavailable' ? '문항 다시 확인하기' : '틀린 유형 연습하기'}
            onPress={() => openLevelPractice(remediation.assessment_id, entry.concept_id, entry.type_code)} />}
        </View>)}
      </View>}
      <View style={styles.filter}>
        <View style={styles.flex}><Button plain={wrongOnly} text="전체 문제" onPress={() => setWrongOnly(false)} /></View>
        <View style={styles.flex}><Button plain={!wrongOnly} text="틀린 문제·해설 보기" onPress={() => setWrongOnly(true)} /></View>
      </View>
      {!resultItems.length && <View style={ui.card}><Text style={ui.body}>복습할 오답이 없어요.</Text></View>}
      {resultItems.map(({ item, index }) => <View key={item.id} style={ui.card}>
        <Pressable accessibilityRole="button" accessibilityState={{ expanded: expanded === item.id }}
          style={[ui.row, styles.resultHeader]} onPress={() => setExpanded(previous => previous === item.id ? null : item.id)}>
          <View style={styles.flex}>
            <Text style={ui.h3}>{index + 1}번{item.type_name ? ` · ${item.type_name}` : ''}</Text>
            <Text style={ui.caption}>{item.judgement ? judgements[item.judgement] : '해설 보기'}</Text>
          </View>
          <Text style={ui.link}>{expanded === item.id ? '접기 ▲' : '보기 ▼'}</Text>
        </Pressable>
        {expanded === item.id && <ResultItem item={item} openConcept={setConcept} />}
      </View>)}
    </ScrollView>
    <View style={[styles.footer, styles.resultFooter, { paddingBottom: Math.max(10, safe.bottom) }]}>
      {!!error && <Text accessibilityRole="alert" style={ui.error}>{error}</Text>}
      <Button text={busy ? '다음 회차 준비 중…' : '다음 테스트 10문제 풀기'} disabled={busy} onPress={() => { void next(); }} />
    </View>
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
    <Text accessibilityRole="header" style={ui.h3}>전체 풀이</Text>
    {item.solution_steps?.length ? <MathText text={item.solution_steps.map((step, index) => `${index + 1}. ${step}`).join('\n\n')} />
      : <Text style={ui.caption}>확인할 수 있는 풀이가 없어요.</Text>}
    {!!item.concepts?.length && <>
      <Text accessibilityRole="header" style={ui.h3}>개념·예제 보기</Text>
      {item.concepts.map(concept => <Button key={concept.concept_id} plain text={concept.title} onPress={() => openConcept(concept)} />)}
    </>}
  </>;
}

const styles = StyleSheet.create({
  content: { width: '100%', maxWidth: 620, alignSelf: 'center' },
  intro: { backgroundColor: colors.navy, borderColor: colors.navy, padding: 20 },
  introTitle: { fontFamily: fonts.bold, fontSize: 22, lineHeight: 33, color: colors.white },
  introBody: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 23, color: '#E9F0FD' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 7 },
  number: { width: '18%', minHeight: 45, borderRadius: 10, borderWidth: 1, borderColor: colors.border,
    alignItems: 'center', justifyContent: 'center', backgroundColor: colors.white },
  entered: { backgroundColor: colors.paleYellow, borderColor: colors.yellow },
  selected: { backgroundColor: colors.navy, borderColor: colors.navy },
  numberText: { fontFamily: fonts.bold, color: colors.navy, fontSize: 13 },
  selectedText: { color: colors.white },
  input: { minHeight: 46, borderWidth: 1, borderColor: colors.border, borderRadius: 12, paddingHorizontal: 12,
    fontSize: 16, fontFamily: fonts.medium, color: colors.text, backgroundColor: colors.white },
  footer: { flexDirection: 'row', gap: 8, paddingHorizontal: 16, paddingTop: 10, borderTopWidth: 1,
    borderColor: colors.border, backgroundColor: colors.white, width: '100%', maxWidth: 620, alignSelf: 'center' },
  resultFooter: { flexDirection: 'column' },
  filter: { flexDirection: 'row', gap: 8 },
  flex: { flex: 1 },
  resultHeader: { minHeight: 44 },
  remediation: { gap: 6, borderTopWidth: 1, borderColor: colors.border, paddingTop: 10 },
});
