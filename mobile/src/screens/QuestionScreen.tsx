import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { ActivityIndicator, Alert, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useSession } from '../auth/SessionProvider';
import { colors, fonts } from '../theme';
import { Icon } from '../components/Icon';
import { MathText } from '../question/MathText';
import { pickPhoto, ProblemPhoto } from '../question/Photo';
import { WorkPhotoModal } from '../question/WorkPhotoModal';
import { questionMessage } from '../question/api';
import { alternativeCurrent, lastSubmitted, practiceReview, emptyDraft, sameWork, solvedCurrent, guidanceKind, nextHintIntent } from '../question/state';
import { questionApi, useQuestionFlow } from '../question/useQuestionFlow';
import { newQuestionAction, type QuestionDraft } from '../question/state';
import type { TutorSnapshot } from '../question/types';
import { formatStudyDate } from '../study/model';

export function QuestionScreen() {
  const {teacherName}=useSession();
  const flow = useQuestionFlow(); const { draft, snapshot, busy, locked } = flow;
  const insets = useSafeAreaInsets(); const params = useLocalSearchParams<{ resume?: string; session?: string; origin?: string; fresh?: string }>();
  const [photoSourceOpen, setPhotoSourceOpen] = useState(false);
  const [photoSession, setPhotoSession] = useState<number | null>(null); const [original, setOriginal] = useState(false);
  const [answerSession, setAnswerSession] = useState<number | null>(null); const [historySession, setHistorySession] = useState<number | null>(null);
  const photoModal = !!snapshot && photoSession === snapshot.id;
  const answerOpen = !!snapshot && answerSession === snapshot.id;
  const historyOpen = !!snapshot && historySession === snapshot.id;
  const setPhotoModal = (open: boolean) => setPhotoSession(open ? snapshot?.id ?? null : null);
  const setAnswerOpen = (open: boolean) => setAnswerSession(open ? snapshot?.id ?? null : null);
  const [resumeManual, setResumeManual] = useState(false);
  const resumeOpen = resumeManual || params.resume === '1';
  const resumeKey = `${resumeOpen}:${params.resume ?? ''}`;
  const [resumeResult, setResumeResult] = useState<{ key: string; items: TutorSnapshot[]; error: string } | null>(null);
  const resumeLoading = resumeOpen && resumeResult?.key !== resumeKey;
  const sessions = resumeResult?.key === resumeKey ? resumeResult.items : [];
  const resumeError = resumeResult?.key === resumeKey ? resumeResult.error : '';
  const setResumeOpen = (open: boolean) => {
    if (open) { setResumeResult(null); setResumeManual(true); }
    else { setResumeManual(false); router.setParams({ resume: '' }); }
  };
  const pickerLock = useRef(false);
  const openSession = flow.openSession;
  const updateDraft = flow.update;
  useEffect(() => {
    if (!flow.hydrated) return;
    if (params.origin === 'today' || params.origin === 'continue' || params.origin === 'question' || params.origin === 'learning') { updateDraft({ origin: params.origin }); router.setParams({ origin: '' }); }
    const id = Number(params.session);
    if (params.session && Number.isSafeInteger(id) && id > 0) { void openSession(id); router.setParams({ session: '' }); }
  }, [flow.hydrated, params.session, params.origin, openSession, updateDraft]);
  useEffect(() => {
    if (!resumeOpen) return; const c = new AbortController();
    questionApi.sessions(c.signal).then(items => {
      if (!c.signal.aborted) setResumeResult({ key: resumeKey, items: items.filter(s => s.is_current && !s.state.solved), error: '' });
    }).catch(e => { if (!c.signal.aborted) setResumeResult({ key: resumeKey, items: [], error: questionMessage(e) }); });
    return () => c.abort();
  }, [resumeOpen, resumeKey]);
  async function selectPhoto(camera = false) {
    if (busy || pickerLock.current) return; pickerLock.current = true;
    try { const photo = await pickPhoto(camera); if (photo) await flow.choosePhoto(photo); }
    catch (e) { flow.setError(questionMessage(e)); }
    finally { pickerLock.current = false; }
  }
  const resetFlow = flow.reset, setFlowError = flow.setError, setFlowNotice = flow.setNotice;
  const newQuestion = useCallback((origin: QuestionDraft['origin'] = 'question') => {
    const action = newQuestionAction(draft, snapshot, !!flow.asset);
    if (busy || flow.running || action === 'blocked') { setFlowNotice('진행 중인 요청을 먼저 확인해 주세요. 작성한 내용은 그대로 두었어요.'); return; }
    const clear = () => { void resetFlow().then(() => updateDraft({ origin })).catch(e => setFlowError(questionMessage(e))); };
    if (action === 'reset') { clear(); return; }
    Alert.alert('새 문제를 질문할까요?', '제출한 기록은 유지돼요. 아직 제출하지 않은 입력을 두고 새 문제를 시작할 수 있어요.', [
      { text: '취소', style: 'cancel' }, { text: '새 문제', onPress: clear },
    ]);
  }, [busy, draft, snapshot, flow.asset, flow.running, resetFlow, setFlowError, setFlowNotice, updateDraft]);
  const freshHandled = useRef(false);
  useEffect(() => {
    if (params.fresh !== '1') { freshHandled.current = false; return; }
    if (!flow.hydrated || freshHandled.current) return;
    freshHandled.current = true;
    router.setParams({ fresh: '' });
    // Home explicitly starts a fresh input; per-session drafts remain resumable.
    void resetFlow(true).then(() => updateDraft({ origin: params.origin === 'learning' ? 'learning' : 'question' })).catch(e => setFlowError(questionMessage(e)));
  }, [params.fresh, params.origin, flow.hydrated, resetFlow, updateDraft, setFlowError]);
  function back() {
    if (draft.stage === 'review' && !busy) { flow.update({ stage: 'input' }); return; }
    router.navigate(draft.origin === 'today' ? '/(tabs)/today' : draft.origin === 'continue' ? '/(tabs)/continue' : draft.origin === 'learning' ? '/(tabs)/learning' : '/(tabs)');
  }
  const steps = draft.steps.filter(s => s.state !== 'deleted');
  const review = practiceReview(snapshot, draft);
  const submission = snapshot && lastSubmitted(snapshot);
  const alternative = alternativeCurrent(snapshot, draft);
  const solved = solvedCurrent(snapshot, draft.steps, draft.entry);
  const last = snapshot?.events.at(-1);
  const currentResponse = last && sameWork(last.steps, draft.steps) ? last : null;
  const answer = [...(snapshot?.events ?? [])].reverse().find(e => e.intent === 'answer' && e.response.action === 'answer');
  const latestGuidance = [...(snapshot?.events ?? [])].reverse().find(e => e.intent !== 'answer' && sameWork(e.steps, draft.steps));
  const guidance = guidanceKind(latestGuidance);
  const hint = guidance === 'hint' ? latestGuidance : null;
  const notice = guidance === 'notice' ? latestGuidance : null;
  const hintIntent = nextHintIntent(latestGuidance);
  const solving = draft.stage === 'solve';
  const today = solving && draft.origin === 'today';
  const path = flow.path;
  const completedSession = !!snapshot && (path?.mobile_review?.last_completed_session_id === snapshot.id ||
    path?.history.some(item => item.session_id === snapshot.id && item.status === 'completed' &&
      (item.outcome.code === 'review_tutoring_complete' || item.outcome.code === 'independent_pass' || item.outcome.code === 'independent_assisted_complete' || item.outcome.code === 'review_pass' || item.outcome.code === 'review_assisted_complete')));
  const completedReviews = path?.mobile_review?.review_count ?? path?.review_count ?? 0;
  const reviewRound = Math.max(1, Math.min(3, completedReviews + (completedSession ? 0 : 1)));
  const nextReview = formatStudyDate(path?.mobile_review?.due_at ?? path?.review_due_at ?? path?.next_action.available_at);
  const pathWaiting = flow.path?.phase === 'review_due' && !flow.path.next_action.available;
  return <View style={styles.page}>
    <View style={[styles.header, { paddingTop: insets.top, height: insets.top + 62 }]}><Pressable accessibilityRole="button" accessibilityLabel="뒤로" onPress={back} style={styles.back}><Text style={styles.backText}>←</Text></Pressable><Text numberOfLines={1} style={[styles.headerText,{flexShrink:1}]}>{today ? '오늘 할 학습' : solving ? `${teacherName} 선생님` : '문제 내용 확인'}</Text></View>
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : 'height'} keyboardVerticalOffset={0}>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>
        <Text style={styles.eyebrow}>{today ? '오늘의 복습 · 새 문제' : solving ? `${teacherName} 선생님 · ${snapshot?.state.solved ? '풀이 확인' : '학습 중'}` : '문제 등록'}</Text>
        <Text style={styles.title}>{today ? '배운 내용을 복습해봅시다' : solving ? snapshot?.attempt_mode === 'review' ? '배운 내용을 다시 풀어봐요' : snapshot?.attempt_mode === 'independent' ? '이번에는 혼자 풀어봐요' : '한 단계씩 풀어봐요' : '문제 내용 확인'}</Text>
        {(!flow.hydrated || solving && !snapshot && !flow.error) && <ActivityIndicator color={colors.navy} style={{ marginVertical: 24 }} />}
        {!!busy && <View accessibilityLiveRegion="polite" style={styles.progress}><ActivityIndicator color={colors.navy} /><Text style={styles.body}>{busy}</Text></View>}
        {!!flow.storageError && <Text accessibilityRole="alert" style={styles.error}>{flow.storageError}</Text>}
        {!!flow.error && <View style={styles.errorBox}><Text accessibilityRole="alert" style={styles.error}>{flow.error}</Text>{solving && <Button label="저장 상태 다시 확인" disabled={!!busy} onPress={() => { void flow.refresh(); }} />}{solving && !snapshot && <Button label="새 문제 입력으로" disabled={!!busy} onPress={() => Alert.alert('새 문제를 입력할까요?', '기기에 남은 미제출 입력은 지워져요. 서버에 제출한 기록은 그대로 남아요.', [{ text: '취소', style: 'cancel' }, { text: '새 문제', onPress: () => { void flow.reset().catch(e => flow.setError(questionMessage(e))); } }])} />}</View>}
        {!!flow.notice && <Text accessibilityLiveRegion="polite" style={styles.body}>{flow.notice}</Text>}

        {flow.hydrated && draft.stage === 'input' && <>
          <View style={styles.card}>
            <View accessibilityRole="tablist" style={styles.modeTabs}>{(['photo', 'text'] as const).map(mode => <Pressable key={mode} accessibilityRole="tab" accessibilityState={{ selected: draft.mode === mode }} disabled={!!busy} onPress={() => {
              if (draft.mode !== mode) { flow.update({ ...emptyDraft(), mode, text: draft.text }); flow.setError(''); }
            }} style={[styles.mode, draft.mode === mode && styles.selectedMode]}><Text style={styles.modeText}>{mode === 'photo' ? '사진' : '수식 입력'}</Text></Pressable>)}</View>
            {draft.mode === 'photo' ? <>
              <Text style={styles.cardTitle}>문제 사진과 범위를 선택하세요</Text>
              <Pressable accessibilityRole="button" accessibilityLabel="문제 사진 선택 또는 촬영" disabled={!!busy} onPress={() => setPhotoSourceOpen(true)} style={styles.upload}>
                {flow.asset || draft.submissionId ? <View style={{ width: '100%' }}><ProblemPhoto uri={flow.asset?.uri} id={draft.submissionId} /><Text style={styles.caption}>눌러서 다른 사진 선택 또는 촬영</Text></View> : <><Text style={styles.small}>사진을 이곳에 올려주세요</Text><Icon name="image-plus" size={44} /><Text style={styles.caption}>문제 한 개가 잘 보이는 사진 · 최대 30MB</Text></>}
              </Pressable>
              <Text style={styles.body}>사진을 고른 뒤 풀 문제만 남도록 범위를 조절해 주세요.</Text>
              <Button yellow label={draft.jobId ? '인식 결과 이어서 확인하기' : draft.submissionId ? '다시 인식하기' : '문제 인식하기'} disabled={!!busy || !flow.asset && !draft.submissionId} onPress={() => { void flow.recognize(); }} />
            </> : <>
              <Text style={styles.cardTitle}>문제의 수식을 직접 입력하세요</Text><Text style={styles.small}>문제의 수식</Text>
              <TextInput testID="question-text" accessibilityLabel="문제의 수식" placeholder="예: 2x + 3 = 11을 풀어라." placeholderTextColor={colors.muted} value={draft.text} multiline maxLength={24000} editable={!busy}
                onChangeText={text => flow.update({ text, submissionId: undefined, jobId: undefined })} style={[styles.input, styles.problemInput]} />
              {!!draft.text.trim() && <View style={styles.mathBox}><Text style={styles.caption}>입력 미리보기</Text><MathText text={draft.text} /></View>}
              <Button yellow label="입력 내용 확인하기" disabled={!!busy || !draft.text.trim()} onPress={() => { void flow.textReview(); }} />
            </>}
          </View>

        </>}

        {draft.stage === 'review' && <>
          <Text style={styles.body}>문제 내용이 맞는지 확인하고, 잘못 읽은 부분을 고쳐 주세요.</Text>
          <Card number="01" title={draft.mode === 'photo' ? '원본 사진' : '입력한 문제'}>{draft.mode === 'photo' ? <ProblemPhoto id={draft.submissionId} uri={flow.asset?.uri} /> : <View style={styles.mathBox}><MathText text={draft.text} /></View>}</Card>
          <Card number="02" title="확인할 문제"><MathText text={draft.reviewText} /><Text style={styles.small}>문제 내용 수정</Text>
            <TextInput accessibilityLabel="확인할 문제 내용" multiline value={draft.reviewText} editable={!busy} maxLength={24000} style={[styles.input, styles.problemInput]}
              onChangeText={reviewText => flow.update({ reviewText, choiceId: undefined, targetText: '' })} />
            {targetsForCurrent() && flow.targets!.status === 'selection_required' && <View style={{ gap: 8 }}><Text style={styles.cardTitle}>이번에 풀 소문항을 골라 주세요</Text>{flow.targets!.choices.map(choice => <Pressable key={choice.id} accessibilityRole="radio" accessibilityState={{ checked: draft.choiceId === choice.id }} disabled={!!busy}
              onPress={() => flow.update({ choiceId: choice.id, targetText: choice.target_text })} style={[styles.choice, draft.choiceId === choice.id && styles.chosen]}><Text style={styles.small}>{choice.label}</Text><MathText text={choice.display_text} /></Pressable>)}</View>}
            <Button yellow label={targetsForCurrent() && flow.targets!.status === 'selection_required' ? '선택한 문제 풀기' : '문제 내용이 맞아요 · 풀이 시작'} disabled={!!busy || !draft.reviewText.trim() || !!(targetsForCurrent() && flow.targets!.status === 'selection_required' && !draft.choiceId)} onPress={() => { void flow.confirm(); }} />
          </Card>
        </>}

        {solving && snapshot && <>
          {!snapshot.is_current && <Text style={styles.error}>문제 내용이 변경되어 이전 풀이를 보고 있어요. 새 문제를 확인한 뒤 다시 시작해 주세요.</Text>}
          {snapshot.target_selection?.status === 'selection_required' && <View style={styles.card}><Text style={styles.cardTitle}>이번에 풀 소문항을 선택해 주세요</Text><Text style={styles.body}>{snapshot.target_selection.message}</Text>{snapshot.target_selection.choices.map(choice => <Pressable key={choice.id} accessibilityRole="button" disabled={!!busy || !snapshot.is_current} style={styles.choice} onPress={() => { void flow.chooseTarget(choice); }}><Text style={styles.small}>{choice.label}</Text><MathText text={choice.display_text} /></Pressable>)}</View>}
          <Card number="01" title={today ? '오늘 복습할 문제' : '문제'}><View style={styles.mathBox}><MathText text={snapshot.target_text} /></View>
            <Pressable accessibilityRole="button" onPress={() => setOriginal(true)} style={styles.link}><Text style={styles.linkText}>원본 문제와 입력 내용 확인 →</Text></Pressable>
            {!!snapshot.type_match?.selected_type && <Text style={styles.caption}>{snapshot.type_match.selected_type.source_topic_name}</Text>}
            {flow.retryableType && <>
              <Text style={styles.caption}>사진 문제의 유형이 확인되면 같은 유형의 연습과 복습을 연결해요.</Text>
              <Button label="유형 다시 확인" disabled={!!busy} onPress={() => { void flow.retryType(); }} />
            </>}
            {snapshot.attempt_mode === 'review' && <View style={{ flexDirection: 'row', gap: 10 }}>{[1, 2, 3].map(round => <View key={round} style={{ flex: 1, minHeight: 30, borderRadius: 16, borderWidth: 1, borderColor: '#E8E7F4', backgroundColor: round === reviewRound ? '#FFF9DB' : colors.white, alignItems: 'center', justifyContent: 'center' }}><Text style={styles.small}>{round}차{round < reviewRound || completedSession && round === reviewRound ? ' 완료' : ''}</Text></View>)}</View>}
          </Card>
            <Card number="02" title={answerOpen ? '정답과 풀이' : '한 단계씩 풀어봐요'} action={<Pressable accessibilityRole="button" accessibilityLabel={answerOpen ? '내 풀이로 돌아가기' : '정답 보기'} disabled={!answerOpen && locked && !answer} onPress={() => {
            if (answerOpen) setAnswerOpen(false); else { setAnswerOpen(true); if (!answer) void flow.send('answer'); }
          }} hitSlop={7} style={styles.answerButton}><Text style={styles.answerText}>{answerOpen ? '내 풀이' : '정답 보기'}</Text></Pressable>}>
            {answerOpen ? <>
              {answer ? <View style={styles.mathBox}><Text style={styles.caption}>정답과 단계별 풀이</Text><MathText text={answer.response.message} /></View> : currentResponse?.intent === 'answer' ? <MathText text={currentResponse.response.message} /> : <Text style={styles.body}>{busy ? '정답과 풀이를 불러오고 있어요…' : '아직 정답과 풀이를 받지 못했어요. 저장 상태를 확인한 뒤 다시 시도해 주세요.'}</Text>}
              <Text style={styles.body}>정답을 확인해도 자동으로 풀이 완료가 되지는 않아요.</Text>
              <Button label="내 풀이로 돌아가기" onPress={() => setAnswerOpen(false)} />
            </> : <>
              {!!snapshot.target_selection?.work_instruction && <Text style={styles.body}>{snapshot.target_selection.work_instruction}</Text>}
              {steps.map((step, i) => {
                const label = review?.labels.get(step.id) ?? (step.state === 'uncertain' ? '읽기 확인 필요' : '');
                const wrong = review?.numeric.get(step.id) === 'incorrect' ||
                  review?.verification?.steps?.some(row => row.step_id === step.id && row.judgement === 'incorrect');
                return <View key={step.id} style={[styles.workLine, wrong && styles.wrongLine]}>
                  <View style={{ flex: 1 }}>
                    <Text style={styles.caption}>{i + 1}번째 풀이{label && ` · ${label}`}</Text>
                    <MathText text={step.text} />
                  </View>
                  <Pressable accessibilityRole="button" accessibilityLabel={`${i + 1}번째 풀이 지우기`} disabled={locked}
                    onPress={() => flow.deleteStep(step.id)} hitSlop={8} style={styles.minus}>
                    <Icon name="minus" size={18} color="#D64050" />
                  </Pressable>
                </View>;
              })}
              {!!review?.items.length && <View style={styles.mathBox}><Text style={styles.caption}>AI 검토 · 물음별 확인</Text>
                {review.items.map(item => <Text key={item.id} style={styles.body}>{item.label} · {item.result}</Text>)}
              </View>}
              {submission && !sameWork(submission.steps, draft.steps) && <Text style={styles.body}>풀이가 바뀌었어요. ‘풀이 확인’을 눌러 다시 확인해 주세요.</Text>}
              <View style={styles.entryRow}><Pressable accessibilityRole="button" accessibilityLabel="풀이 사진 첨부" disabled={locked} onPress={() => setPhotoModal(true)} hitSlop={6} style={[styles.plus, locked && styles.disabled]}><Icon name="plus" size={20} color={colors.white} /></Pressable>
                <TextInput testID="work-entry" accessibilityLabel="다음 풀이 한 줄" multiline maxLength={10000} value={draft.entry} editable={!locked} onChangeText={entry => flow.update({ entry })} placeholder="다음 풀이 한 줄을 입력해 주세요" placeholderTextColor="#8893A9" style={[styles.input, styles.entry]} />
              </View>
              {!!draft.entry.trim() && <Text style={styles.caption}>입력 중인 줄을 힌트에 반영하려면 먼저 풀이 확인을 눌러 주세요.</Text>}
              <View style={styles.row}>
                <Button label="풀이 확인" navy disabled={locked || !draft.entry.trim() && !steps.length} onPress={() => { void flow.send('submit'); }} />
                <Button label={hintIntent === 'hint' ? '힌트 보기' : '다음 힌트 보기'} yellow disabled={locked || !hintIntent} onPress={() => { if (hintIntent) void flow.send(hintIntent); }} />
              </View>
              <TextInput testID="tutor-followup" accessibilityLabel="궁금한 점 물어보기" multiline maxLength={10000}
                placeholder="어떤 부분이 궁금한가요?" placeholderTextColor={colors.muted}
                value={draft.followUp} editable={!locked} onChangeText={followUp => flow.update({ followUp })} style={styles.input} />
              <Button label="질문 보내기" disabled={locked || !draft.followUp.trim()} onPress={() => { void flow.sendFollowUp(); }} />
              {!!notice && <View style={styles.mathBox}><Text style={styles.cardTitle}>풀이 확인 안내</Text><MathText text={notice.response.message} /></View>}
              {!!hint && <View style={styles.hint}><Text style={styles.cardTitle}>{hint.response.action === 'next_step' ? '다음 풀이 안내' : hint.response.action === 'error_hint' || hint.response.verification?.judgement === 'incorrect' ? '다시 생각해 볼까요?' : hint.response.action === 'scaffold' ? '힌트를 조금 더 살펴봐요' : `${teacherName} 선생님의 힌트`}</Text><MathText text={hint.response.message} /></View>}
              {snapshot.state.answer_revealed && <Text style={styles.caption}>정답을 확인한 문제예요. 도움 없이 푼 기록과 구분해서 저장해요.</Text>}
            </>}
          </Card>
          {(draft.pending || flow.running) && <View style={styles.card}><Text style={styles.cardTitle}>{flow.running ? '선생님이 확인하고 있어요' : '이전 요청을 확인해 주세요'}</Text><Text style={styles.body}>입력한 풀이는 유지돼요. 같은 요청을 다시 확인하면 중복 제출하지 않아요.</Text><Button label="저장 상태 확인" disabled={!!busy} onPress={() => { void flow.refresh(); }} />
            {!flow.running && draft.pending && <><Button yellow label="같은 요청 다시 시도" disabled={!!busy} onPress={() => { setAnswerOpen(draft.pending!.intent === 'answer'); void flow.send(draft.pending!.intent, true); }} /><Button label="입력 수정하기" disabled={!!busy} onPress={flow.discardFailed} /></>}
          </View>}
          {(solved || completedSession || alternative) && <View style={styles.card}><Text style={styles.cardTitle}>{alternative ? '대체 문제로 검산하기' : snapshot.state.assisted ? '도움을 받아 해결했어요!' : '문제를 해결했어요!'}</Text>
            {alternative && <Text style={styles.body}>AI가 검토한 풀이는 독립 성공이나 복습 완료로 기록하지 않아요. 새 문제로 직접 확인할 수 있어요.</Text>}
            {flow.path?.remediation && <><Text style={styles.body}>{flow.path.remediation.text}</Text>{flow.path.remediation.concept_cards.map(card => <View key={card.concept_id} style={styles.mathBox}><Text style={styles.cardTitle}>{card.title}</Text><MathText text={[card.definition, ...(card.rules ?? [])].join('\n')} /></View>)}</>}
            {completedSession && (path?.phase === 'review_due' || path?.status === 'completed') ? <>
              <Text style={styles.body}>{path?.mobile_review?.status === 'completed' || path?.status === 'completed'
                ? '세 번의 복습을 모두 마쳤어요!'
                : snapshot.attempt_mode === 'review' ? `${completedReviews}차 복습을 마쳤어요.` : '독립 풀이를 마쳤어요.'}</Text>
              {nextReview && <Text style={styles.caption}>다음 복습 예정일 · {nextReview}</Text>}
              <Button yellow label={today ? '오늘 할 학습으로' : draft.origin === 'learning' ? '내 학습으로' : '이어서 풀기 목록으로'} onPress={() => router.navigate(today ? '/(tabs)/today' : draft.origin === 'learning' ? '/(tabs)/learning' : '/(tabs)/continue')} />
            </>
            : flow.path ? <><Text style={styles.body}>{flow.path.next_action.reason}</Text>{flow.path.active_session_id && flow.path.active_session_id !== snapshot.id ? <Button yellow label="진행 중인 학습 이어서 풀기" disabled={!!busy} onPress={() => { void flow.openSession(flow.path!.active_session_id!); }} /> : pathWaiting ? <Button yellow label="홈으로 돌아가기" onPress={() => router.navigate('/(tabs)')} /> : <Button yellow label={flow.path.next_action.label} disabled={!!busy || !flow.path.next_action.available} onPress={() => { void flow.advance(); }} />}</> : flow.availability?.available || flow.availability?.remediation_suggestion || flow.availability?.bank_recommendations?.items.length ? <Button yellow label={alternative ? '대체 문제로 검산하기' : flow.availability.remediation_suggestion ? '보충 학습 보기' : '비슷한 문제 풀기'} disabled={!!busy} onPress={() => { void flow.advance(); }} /> : <Text style={styles.body}>{flow.pathError || flow.availability?.reason || '다음 학습을 확인하고 있어요…'}</Text>}

            <Button label="홈으로" onPress={() => router.navigate('/(tabs)')} />
          </View>}
          {!!snapshot.events.length && <View style={styles.card}><Button label={historyOpen ? '이전 안내 접기' : '이전 풀이와 안내 보기'} onPress={() => setHistorySession(historyOpen ? null : snapshot.id)} />{historyOpen && snapshot.events.map(e => <View key={e.id} style={styles.history}><Text style={styles.caption}>{e.student_text ? '내 질문' : e.intent === 'submit' ? '풀이 확인' : e.intent === 'answer' ? '정답과 풀이' : e.intent === 'more_help' ? '추가 힌트' : '힌트'}</Text>{!!e.student_text && <MathText text={e.student_text} />}<MathText text={e.response.message} /></View>)}</View>}
          <Button label="새 문제 질문하기" disabled={!!busy || !!draft.pending || !!flow.running} onPress={() => newQuestion()} />
        </>}
      </ScrollView>
    </KeyboardAvoidingView>
    {photoSourceOpen && <Sheet title="문제 사진 올리기" close={() => setPhotoSourceOpen(false)}><Button label="사진 선택" disabled={!!busy} onPress={() => { setPhotoSourceOpen(false); void selectPhoto(); }} /><Button label="사진 촬영" disabled={!!busy} onPress={() => { setPhotoSourceOpen(false); void selectPhoto(true); }} /></Sheet>}
    {photoModal && snapshot && <WorkPhotoModal key={snapshot.id} sessionId={snapshot.id} revision={snapshot.revision}
      close={() => setPhotoModal(false)} onConflict={() => { void flow.refresh(); }}
      onDirectEntry={() => setPhotoModal(false)} apply={flow.addPhotoSteps} />}
    {original && snapshot && <Sheet title="원본 문제와 입력 내용" close={() => setOriginal(false)}>{snapshot.input_kind === 'photo' && <ProblemPhoto id={snapshot.submission_id} />}<MathText text={snapshot.source_text} /><Text style={styles.caption}>이번에 풀 문제</Text><MathText text={snapshot.target_text} /></Sheet>}
    {resumeOpen && <Sheet title="이어서 풀기" close={() => setResumeOpen(false)}>{resumeLoading ? <ActivityIndicator color={colors.navy} /> : resumeError ? <Text style={styles.error}>{resumeError}</Text> : !sessions.length ? <Text style={styles.body}>아직 풀던 문제가 없어요. 새 문제를 질문해 보세요.</Text> : sessions.map(s => <Pressable key={s.id} accessibilityRole="button" disabled={!!busy} style={styles.choice} onPress={() => { setResumeOpen(false); void flow.openSession(s.id); }}><Text style={styles.caption}>{s.attempt_mode === 'review' ? '복습' : s.attempt_mode === 'independent' ? '힌트 없이 풀기' : '학습 중'}</Text><MathText text={s.target_text} /><Text style={styles.linkText}>이어서 풀기 →</Text></Pressable>)}</Sheet>}
  </View>;
  function targetsForCurrent() { return !!flow.targets && flow.submission?.latest_input?.content_text === draft.reviewText.trim(); }
}
function Card({ number, title, action, children }: { number: string; title: string; action?: ReactNode; children: ReactNode }) {
  return <View style={styles.numberCard}><View style={styles.badge}><Text style={styles.badgeText}>{number}</Text></View>{action && <View style={styles.cardAction}>{action}</View>}<View style={styles.cardHeading}><Text style={styles.cardTitle}>{title}</Text></View>{children}</View>;
}
function Button({ label, onPress, disabled, yellow, navy, lavender, outline }: { label: string; onPress(): void; disabled?: boolean; yellow?: boolean; navy?: boolean; lavender?: boolean; outline?: boolean }) {
  return <Pressable accessibilityRole="button" accessibilityState={{ disabled }} disabled={disabled} onPress={onPress} style={({ pressed }) => [styles.button, outline && { borderColor: colors.yellow }, yellow && styles.yellow, navy && styles.navy, lavender && { backgroundColor: '#DED8F5', borderColor: '#DED8F5' }, disabled && styles.disabled, pressed && { opacity: 0.7 }]}><Text style={[styles.buttonText, navy && { color: colors.white }]}>{label}</Text></Pressable>;
}
function Sheet({ title, children, close }: { title: string; children: ReactNode; close(): void }) {
  return <Modal transparent animationType="slide" onRequestClose={close}><View style={styles.shade}><View accessibilityViewIsModal style={styles.sheet}><View style={styles.sheetHeading}><Text style={styles.cardTitle}>{title}</Text><Pressable accessibilityRole="button" accessibilityLabel="닫기" onPress={close} style={styles.back}><Text style={styles.cardTitle}>×</Text></Pressable></View><ScrollView contentContainerStyle={{ padding: 20, gap: 18 }}>{children}</ScrollView><View style={{ padding: 16 }}><Button label="닫기" onPress={close} /></View></View></View></Modal>;
}
const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: colors.white }, header: { backgroundColor: colors.navy, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12 }, back: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }, backText: { color: colors.white, fontSize: 24 }, headerText: { fontFamily: fonts.bold, fontSize: 14, color: colors.white },
  content: { padding: 16, paddingBottom: 32, gap: 16 }, eyebrow: { fontFamily: fonts.bold, color: '#42628C', fontSize: 11, marginTop: 8 }, title: { fontFamily: fonts.bold, color: colors.navy, fontSize: 22, lineHeight: 34, marginTop: -10, marginBottom: 10 },
  card: { borderColor: colors.border, borderWidth: 1, borderRadius: 18, padding: 18, gap: 16 }, numberCard: { borderColor: colors.border, borderWidth: 1, borderRadius: 18, padding: 18, paddingTop: 52, gap: 16, position: 'relative' }, badge: { position: 'absolute', top: 0, left: 24, height: 29, minWidth: 31, backgroundColor: colors.navy, borderBottomLeftRadius: 7, borderBottomRightRadius: 7, alignItems: 'center', justifyContent: 'center' }, badgeText: { color: colors.white, fontSize: 11, fontFamily: fonts.medium }, cardAction: { position: 'absolute', top: 12, right: 12 }, cardHeading: { minHeight: 35, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }, cardTitle: { fontFamily: fonts.bold, color: colors.navy, fontSize: 15, lineHeight: 25, flexShrink: 1 },
  body: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 23, color: colors.muted }, small: { fontFamily: fonts.medium, fontSize: 12, lineHeight: 22, color: colors.text }, caption: { fontFamily: fonts.regular, fontSize: 10, color: colors.muted, lineHeight: 19 },
  modeTabs: { backgroundColor: '#EFF3F9', padding: 4, borderRadius: 13, flexDirection: 'row', marginBottom: 8 }, mode: { flex: 1, minHeight: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 10 }, selectedMode: { backgroundColor: colors.white, elevation: 2 }, modeText: { fontFamily: fonts.medium, color: colors.text, fontSize: 13 },
  input: { borderColor: colors.border, borderWidth: 1, borderRadius: 14, paddingHorizontal: 13, paddingVertical: 12, color: colors.text, fontFamily: fonts.regular, fontSize: 14, lineHeight: 24, minHeight: 48, textAlignVertical: 'top' }, problemInput: { minHeight: 100, maxHeight: 280 }, mathBox: { padding: 16, backgroundColor: '#EFF3F9', borderRadius: 14, gap: 6 }, upload: { minHeight: 175, borderColor: '#D6DCE8', borderWidth: 1, borderStyle: 'dashed', borderRadius: 14, backgroundColor: '#F7F8FD', alignItems: 'center', justifyContent: 'center', gap: 18, padding: 14 }, uploadIcon: { color: colors.navy, fontSize: 39 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap' }, button: { minHeight: 46, borderRadius: 13, paddingHorizontal: 14, paddingVertical: 11, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.border, alignItems: 'center', justifyContent: 'center' }, yellow: { backgroundColor: colors.yellow, borderColor: colors.yellow }, navy: { backgroundColor: colors.navy, borderColor: colors.navy }, disabled: { opacity: 0.45 }, buttonText: { fontFamily: fonts.bold, color: colors.navy, fontSize: 12, lineHeight: 22, textAlign: 'center' },
  link: { minHeight: 44, justifyContent: 'center' }, linkText: { color: '#42628C', fontFamily: fonts.medium, fontSize: 11, lineHeight: 21 }, answerButton: { borderWidth: 1, borderColor: '#DDE1F3', borderRadius: 20, minHeight: 30, paddingHorizontal: 14, justifyContent: 'center' }, answerText: { fontFamily: fonts.bold, fontSize: 11, color: colors.navy }, entryRow: { flexDirection: 'row', alignItems: 'center', gap: 10 }, plus: { width: 32, height: 32, borderRadius: 16, backgroundColor: colors.navy, justifyContent: 'center', alignItems: 'center' }, plusText: { color: colors.white, fontSize: 24 }, minus: { backgroundColor: '#FFF8F8', width: 28, height: 28, borderRadius: 14, justifyContent: 'center', alignItems: 'center' }, entry: { flex: 1, maxHeight: 150 }, workLine: { flexDirection: 'row', gap: 8, alignItems: 'center', borderWidth: 1, borderColor: colors.border, padding: 10, borderRadius: 14 }, wrongLine: { borderColor: '#D85A68', backgroundColor: '#FFF6F7' }, hint: { backgroundColor: '#FFFCEE', borderWidth: 1, borderColor: '#F4DEA1', padding: 14, borderRadius: 14, gap: 8 },
  error: { color: colors.error, fontFamily: fonts.regular, fontSize: 12, lineHeight: 22 }, errorBox: { backgroundColor: '#FFF1F3', borderRadius: 14, padding: 14, gap: 12 }, progress: { backgroundColor: '#EFF3F9', padding: 14, borderRadius: 14, flexDirection: 'row', alignItems: 'center', gap: 12 }, choice: { borderWidth: 1, borderColor: colors.border, borderRadius: 13, padding: 12, gap: 6 }, chosen: { borderColor: colors.navy, backgroundColor: '#EFF3F9' }, history: { paddingTop: 12, borderTopWidth: 1, borderTopColor: colors.border, gap: 8 }, shade: { flex: 1, justifyContent: 'flex-end', backgroundColor: '#12254C66' }, sheet: { maxHeight: '88%', backgroundColor: colors.white, borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingTop: 10, paddingBottom: 24 }, sheetHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20 },
});
