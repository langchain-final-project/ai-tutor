import { useCallback, useEffect, useRef, useState, type ComponentRef, type ReactNode } from 'react';
import { ActivityIndicator, Alert, Image, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, useWindowDimensions, View } from 'react-native';
import { router, useLocalSearchParams } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useSession } from '../auth/SessionProvider';
import { colors, fonts } from '../theme';
import { Icon } from '../components/Icon';
import { MathText } from '../question/MathText';
import { ReadableEditor } from '../question/ReadableEditor';
import { CameraCaptureModal } from '../question/CameraCaptureModal';
import { WorkLine } from '../question/WorkLine';
import { pickPhoto, ProblemPhoto } from '../question/Photo';
import { WorkPhotoModal } from '../question/WorkPhotoModal';
import { questionMessage } from '../question/api';
import { alternativeCurrent, completionTitle, lastSubmitted, practiceReview, emptyDraft, sameWork, solvedCurrent, guidanceKind, nextHintIntent } from '../question/state';
import { visibleWork } from '../question/stepFeedback';
import { questionApi, useQuestionFlow } from '../question/useQuestionFlow';
import { newQuestionAction, type QuestionDraft } from '../question/state';
import type { TutorSnapshot } from '../question/types';
import { formatStudyDate } from '../study/model';

export function QuestionScreen() {
  return <QuestionScreenContent flow={useQuestionFlow()} />;
}

export type QuestionScreenFlow = ReturnType<typeof useQuestionFlow>;

export function QuestionScreenContent({ flow }: { flow: QuestionScreenFlow }) {
  const {teacherName}=useSession();
  const { draft, snapshot, busy, locked } = flow;
  const insets = useSafeAreaInsets(); const params = useLocalSearchParams<{ resume?: string; session?: string; origin?: string; fresh?: string }>();
  const [photoSourceOpen, setPhotoSourceOpen] = useState(false);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [expandedProblemSession, setExpandedProblemSession] = useState<number | null>(null);
  const entryInput = useRef<ComponentRef<typeof TextInput>>(null);
  const [followUpPanel, setFollowUpPanel] = useState<{ sessionId: number; open: boolean } | null>(null);
  const [photoSession, setPhotoSession] = useState<number | null>(null);
  const [originalSession, setOriginalSession] = useState<number | null>(null);
  const [zoomSession, setZoomSession] = useState<number | null>(null);
  const [answerSession, setAnswerSession] = useState<number | null>(null); const [historySession, setHistorySession] = useState<number | null>(null);
  const followUpOpen = followUpPanel && followUpPanel.sessionId === snapshot?.id ? followUpPanel.open : !!draft.followUp.trim();
  const photoModal = !!snapshot && photoSession === snapshot.id;
  const answerOpen = !!snapshot && answerSession === snapshot.id;
  const historyOpen = !!snapshot && historySession === snapshot.id;
  const originalOpen = !!snapshot && originalSession === snapshot.id;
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
  async function selectPhoto() {
    if (busy || pickerLock.current) return; pickerLock.current = true;
    try { await flow.preparePhoto(); const photo = await pickPhoto(); if (photo) await flow.choosePhoto(photo); }
    catch (e) { flow.setError(questionMessage(e)); }
    finally { pickerLock.current = false; try { await flow.finishPhoto(); } catch (e) { flow.setError(questionMessage(e)); } }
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
  const steps = draft.steps.filter(visibleWork);
  const review = practiceReview(snapshot, draft);
  const submission = snapshot && lastSubmitted(snapshot);
  const alternative = alternativeCurrent(snapshot, draft);
  const solved = snapshot?.id === draft.sessionId && !draft.pending && !flow.running && solvedCurrent(snapshot, draft.steps, draft.entry);
  const last = snapshot?.events.at(-1);
  const currentResponse = last && sameWork(last.steps, draft.steps) ? last : null;
  const answer = [...(snapshot?.events ?? [])].reverse().find(e => e.intent === 'answer' && e.response.action === 'answer');
  const latestGuidance = [...(snapshot?.events ?? [])].reverse().find(e => e.intent !== 'answer' && sameWork(e.steps, draft.steps));
  const guidance = guidanceKind(latestGuidance);
  const hint = guidance === 'hint' ? latestGuidance : null;
  const notice = guidance === 'notice' ? latestGuidance : null;
  const hintIntent = nextHintIntent(latestGuidance);
  const solving = draft.stage === 'solve';
  const problemExpanded = !!snapshot && expandedProblemSession === snapshot.id;
  const today = solving && draft.origin === 'today';
  const path = flow.path;
  const outcome = path?.history.find(item => item.session_id === snapshot?.id && item.status === 'completed')?.outcome;
  const reviewedOnly = outcome?.code === 'review_tutoring_complete';
  const completedSession = !!snapshot && (path?.mobile_review?.last_completed_session_id === snapshot.id || reviewedOnly ||
    outcome?.code === 'independent_pass' || outcome?.code === 'independent_assisted_complete' ||
    outcome?.code === 'review_pass' || outcome?.code === 'review_assisted_complete');
  const completedReviews = path?.mobile_review?.review_count ?? path?.review_count ?? 0;
  const reviewRound = Math.max(1, Math.min(3, completedReviews + (completedSession ? 0 : 1)));
  const nextReview = formatStudyDate(path?.mobile_review?.due_at ?? path?.review_due_at ?? path?.next_action.available_at);
  const pathWaiting = flow.path?.phase === 'review_due' && !flow.path.next_action.available;
  return <View style={[styles.page, solving && styles.solvePage]}>
    <View style={[styles.header, { paddingTop: insets.top, height: insets.top + 62 }]}><Pressable accessibilityRole="button" accessibilityLabel="뒤로" onPress={back} style={styles.back}><Text style={styles.backText}>←</Text></Pressable><Text numberOfLines={1} style={[styles.headerText,{flex:1}]}>{today ? '오늘 할 학습' : solving ? `${teacherName} 선생님` : '문제 내용 확인'}</Text>{solving && <Pressable accessibilityRole="button" accessibilityLabel="새 문제 질문하기" accessibilityState={{ disabled: !!busy || !!draft.pending || !!flow.running }} disabled={!!busy || !!draft.pending || !!flow.running} onPress={() => newQuestion()} style={[styles.newQuestion, (!!busy || !!draft.pending || !!flow.running) && styles.disabled]}><Text style={styles.newQuestionText}>새 문제</Text></Pressable>}</View>
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : 'height'} keyboardVerticalOffset={0}>
      <ScrollView style={{ flex: 1 }} keyboardShouldPersistTaps="handled" contentContainerStyle={[styles.content, solving && styles.solveContent]}>
        {!solving && <>
          <Text style={styles.eyebrow}>문제 등록</Text>
          <Text style={styles.title}>문제 내용 확인</Text>
        </>}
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
          <Card number="02" title="확인할 문제"><ReadableEditor label="문제 내용 수정" value={draft.reviewText} disabled={!!busy}
              change={reviewText => flow.update({ reviewText, choiceId: undefined, targetText: '' })} />
            {targetsForCurrent() && flow.targets!.status === 'selection_required' && <View style={{ gap: 8 }}><Text style={styles.cardTitle}>이번에 풀 소문항을 골라 주세요</Text>{flow.targets!.choices.map(choice => <Pressable key={choice.id} accessibilityRole="radio" accessibilityState={{ checked: draft.choiceId === choice.id }} disabled={!!busy}
              onPress={() => flow.update({ choiceId: choice.id, targetText: choice.target_text })} style={[styles.choice, draft.choiceId === choice.id && styles.chosen]}><Text style={styles.small}>{choice.label}</Text><MathText text={choice.display_text} /></Pressable>)}</View>}
            <Button yellow label={targetsForCurrent() && flow.targets!.status === 'selection_required' ? '선택한 문제 풀기' : '문제 내용이 맞아요 · 풀이 시작'} disabled={!!busy || !draft.reviewText.trim() || !!(targetsForCurrent() && flow.targets!.status === 'selection_required' && !draft.choiceId)} onPress={() => { void flow.confirm(); }} />
          </Card>
        </>}

        {solving && snapshot && <>
          {!snapshot.is_current && <Text style={styles.error}>문제 내용이 변경되어 이전 풀이를 보고 있어요. 새 문제를 확인한 뒤 다시 시작해 주세요.</Text>}
          {snapshot.target_selection?.status === 'selection_required' && <View style={styles.card}><Text style={styles.cardTitle}>이번에 풀 소문항을 선택해 주세요</Text><Text style={styles.body}>{snapshot.target_selection.message}</Text>{snapshot.target_selection.choices.map(choice => <Pressable key={choice.id} accessibilityRole="button" disabled={!!busy || !snapshot.is_current} style={styles.choice} onPress={() => { void flow.chooseTarget(choice); }}><Text style={styles.small}>{choice.label}</Text><MathText text={choice.display_text} /></Pressable>)}</View>}
          <View style={[styles.card, styles.problemCard]}>
            <View style={styles.problemHeading}><Text style={styles.problemLabel}>{today ? '오늘 복습할 문제' : '문제'}</Text><Pressable accessibilityRole="button" accessibilityLabel="문제 펼치기·접기" accessibilityState={{ expanded: problemExpanded }} onPress={() => setExpandedProblemSession(problemExpanded ? null : snapshot.id)} style={styles.problemToggle}><Text style={styles.linkText}>{problemExpanded ? '접기 ∧' : '펼치기 ∨'}</Text></Pressable></View>
            <View testID="tutor-problem-body" style={!problemExpanded && styles.problemCollapsed}><MathText text={snapshot.target_text} /></View>
            <Pressable accessibilityRole="button" accessibilityLabel="원본 문제와 입력 내용" accessibilityState={{ expanded: originalOpen }} onPress={() => setOriginalSession(originalOpen ? null : snapshot.id)} style={styles.link}><Text style={styles.linkText}>{snapshot.input_kind === 'photo' ? '원본 사진' : '입력 원문'} {originalOpen ? '접기 ∧' : '보기 ∨'}</Text></Pressable>
            {originalOpen && <View testID="inline-original" style={styles.originalPanel}>{snapshot.input_kind === 'photo' ? <Pressable accessibilityRole="button" accessibilityLabel="원본 사진 확대" onPress={() => setZoomSession(snapshot.id)}><ProblemPhoto id={snapshot.submission_id} /><Text style={styles.caption}>사진을 누르면 크게 볼 수 있어요.</Text></Pressable> : <MathText text={snapshot.source_text} />}</View>}
            {!!snapshot.type_match?.selected_type && <Text style={styles.caption}>{snapshot.type_match.selected_type.source_topic_name}</Text>}
            {flow.retryableType && <>
              <Text style={styles.caption}>사진 문제의 유형이 확인되면 같은 유형의 연습과 복습을 연결해요.</Text>
              <Button label="유형 다시 확인" disabled={!!busy} onPress={() => { void flow.retryType(); }} />
            </>}
            {snapshot.attempt_mode === 'review' && <View style={{ flexDirection: 'row', gap: 10 }}>{[1, 2, 3].map(round => <View key={round} style={{ flex: 1, minHeight: 30, borderRadius: 16, borderWidth: 1, borderColor: '#E8E7F4', backgroundColor: round === reviewRound ? '#FFF9DB' : colors.white, alignItems: 'center', justifyContent: 'center' }}><Text style={styles.small}>{round}차{round < reviewRound || completedSession && round === reviewRound ? ' 완료' : ''}</Text></View>)}</View>}
          </View>
          <View style={[styles.card, styles.workCard]}>
            <View accessibilityRole="tablist" style={styles.workTabs}>
              <Pressable accessibilityRole="tab" accessibilityLabel="내 풀이로 돌아가기" accessibilityState={{ selected: !answerOpen }} onPress={() => setAnswerOpen(false)} style={[styles.workTab, !answerOpen && styles.activeWorkTab]}><Text style={[styles.workTabText, !answerOpen && styles.activeWorkTabText]}>내 풀이</Text></Pressable>
              <Pressable accessibilityRole="tab" accessibilityLabel="정답과 풀이 보기" accessibilityState={{ selected: answerOpen, disabled: !answerOpen && locked && !answer }} disabled={!answerOpen && locked && !answer} onPress={() => { setAnswerOpen(true); if (!answer && !answerOpen) void flow.send('answer'); }} style={[styles.workTab, answerOpen && styles.activeWorkTab, !answerOpen && locked && !answer && styles.disabled]}><Text style={[styles.workTabText, answerOpen && styles.activeWorkTabText]}>정답·해설</Text></Pressable>
            </View>
            {answerOpen ? <>
              {answer ? <View style={styles.mathBox}><Text style={styles.caption}>정답과 단계별 풀이</Text><MathText text={answer.response.message} /></View> : currentResponse?.intent === 'answer' ? <MathText text={currentResponse.response.message} /> : <Text style={styles.body}>{busy ? '정답과 풀이를 불러오고 있어요…' : '아직 정답과 풀이를 받지 못했어요. 저장 상태를 확인한 뒤 다시 시도해 주세요.'}</Text>}
              <Text style={styles.body}>정답을 확인해도 자동으로 풀이 완료가 되지는 않아요.</Text>
            </> : <>
              {!!snapshot.target_selection?.work_instruction && <Text style={styles.body}>{snapshot.target_selection.work_instruction}</Text>}
              {steps.map((step, i) => (
                <WorkLine key={step.id} step={step} position={i + 1} feedback={review?.lines.get(step.id)}
                  locked={locked} onDelete={() => flow.deleteStep(step.id)} />
              ))}
              {!!review?.items.length && <ReviewDetails key={submission?.request_id} items={review.items} />}
              {submission && !sameWork(submission.steps, draft.steps) && <Text style={styles.body}>풀이가 바뀌었어요. ‘풀이 확인’을 눌러 다시 확인해 주세요.</Text>}
              <Pressable accessibilityRole="button" accessibilityLabel="다음 풀이 입력" disabled={locked} onPress={() => entryInput.current?.focus()} style={[styles.addLine, locked && styles.disabled]}><Text style={styles.linkText}>＋ 풀이 줄 추가</Text></Pressable>
            </>}
            {!answerOpen && !!(notice || hint || snapshot.state.answer_revealed) && <View style={styles.workFeedback}>
              {!!notice && <View style={styles.mathBox}><Text style={styles.cardTitle}>풀이 확인 안내</Text><MathText text={notice.response.message} /></View>}
              {!!hint && <View style={styles.hint}><Text style={styles.cardTitle}>{hint.response.action === 'next_step' ? '다음 풀이 안내' : hint.response.action === 'error_hint' || hint.response.verification?.judgement === 'incorrect' ? '다시 생각해 볼까요?' : hint.response.action === 'scaffold' ? '힌트를 조금 더 살펴봐요' : `${teacherName} 선생님의 힌트`}</Text><MathText text={hint.response.message} /></View>}
              {snapshot.state.answer_revealed && <Text style={styles.caption}>정답을 확인한 문제예요. 도움 없이 푼 기록과 구분해서 저장해요.</Text>}
            </View>}
            {!answerOpen && <>
              <Pressable accessibilityRole="button" accessibilityLabel="궁금한 점 물어보기"
                accessibilityState={{ expanded: followUpOpen }} style={styles.link}
                onPress={() => setFollowUpPanel({ sessionId: snapshot.id, open: !followUpOpen })}>
                <Text style={styles.linkText}>궁금한 점 물어보기 {followUpOpen ? '∧' : '∨'}{!followUpOpen && !!draft.followUp.trim() && ' · 작성 중'}</Text>
              </Pressable>
              {followUpOpen && <>
                <TextInput testID="tutor-followup" accessibilityLabel="질문 내용" multiline maxLength={10000}
                  placeholder="어떤 부분이 궁금한가요?" placeholderTextColor={colors.muted}
                  value={draft.followUp} editable={!locked} onChangeText={followUp => flow.update({ followUp })} style={styles.input} />
                <Button label="질문 보내기" disabled={locked || !draft.followUp.trim()} onPress={() => { void flow.sendFollowUp(); }} />
              </>}
            </>}
            <Pressable accessibilityRole="button" accessibilityLabel="이전 풀이와 안내" accessibilityState={{ expanded: historyOpen, disabled: !snapshot.events.length }} disabled={!snapshot.events.length} onPress={() => setHistorySession(historyOpen ? null : snapshot.id)} style={[styles.link, !snapshot.events.length && styles.disabled]}><Text style={styles.linkText}>이전 안내 {historyOpen ? '접기 ∧' : '보기 ∨'}</Text></Pressable>
            {historyOpen && <View testID="inline-history">{snapshot.events.map(e => <View key={e.id} style={styles.history}><Text style={styles.caption}>{e.intent === 'submit' ? '풀이 확인' : e.intent === 'answer' ? '정답과 풀이' : e.student_text ? '질문과 답변' : e.intent === 'more_help' ? '추가 힌트' : '힌트'}</Text>{!!e.student_text && <MathText text={e.student_text} />}<MathText text={e.response.message} /></View>)}</View>}
          </View>
          {(draft.pending || flow.running) && <View style={styles.card}><Text style={styles.cardTitle}>{flow.running ? '선생님이 확인하고 있어요' : '이전 요청을 확인해 주세요'}</Text><Text style={styles.body}>입력한 풀이는 유지돼요. 같은 요청을 다시 확인하면 중복 제출하지 않아요.</Text><Button label="저장 상태 확인" disabled={!!busy} onPress={() => { void flow.refresh(); }} />
            {!flow.running && draft.pending && <><Button yellow label="같은 요청 다시 시도" disabled={!!busy} onPress={() => { setAnswerOpen(draft.pending!.intent === 'answer'); void flow.send(draft.pending!.intent, true); }} /><Button label="입력 수정하기" disabled={!!busy} onPress={flow.discardFailed} /></>}
          </View>}
          {(solved || completedSession || alternative) && <View style={styles.card}><Text style={styles.cardTitle}>{alternative ? '다른 문제로 확인해요' : completionTitle(snapshot.state, solved, reviewedOnly)}</Text>
            {reviewedOnly ? <Text style={styles.body}>AI가 문제와 풀이를 대조해 맞다고 판단했어요. 독립 풀이 성공 여부는 다음 문제에서 확인해요.</Text>
              : alternative && <Text style={styles.body}>풀이 전체를 수학적으로 검증하지 못해 독립 성공으로 기록하지 않아요.</Text>}
            {flow.path?.remediation && <><Text style={styles.body}>{flow.path.remediation.text}</Text>{flow.path.remediation.concept_cards.map(card => <View key={card.concept_id} style={styles.mathBox}><Text style={styles.cardTitle}>{card.title}</Text><MathText text={[card.definition, ...(card.rules ?? [])].join('\n')} /></View>)}</>}
            {completedSession && (path?.phase === 'review_due' || path?.status === 'completed') ? <>
              <Text style={styles.body}>{path?.mobile_review?.status === 'completed' || path?.status === 'completed'
                ? '세 번의 복습을 모두 마쳤어요!'
                : snapshot.attempt_mode === 'review' ? `${completedReviews}차 복습을 마쳤어요.`
                : outcome?.independent_verified ? '독립 풀이를 마쳤어요.' : '다음 복습 일정을 확인해 주세요.'}</Text>
              {nextReview && <Text style={styles.caption}>다음 복습 예정일 · {nextReview}</Text>}
              <Button yellow label={today ? '오늘 할 학습으로' : draft.origin === 'learning' ? '내 학습으로' : '이어서 풀기 목록으로'} onPress={() => router.navigate(today ? '/(tabs)/today' : draft.origin === 'learning' ? '/(tabs)/learning' : '/(tabs)/continue')} />
            </>
            : flow.path ? <><Text style={styles.body}>{flow.path.next_action.reason}</Text>{flow.path.active_session_id && flow.path.active_session_id !== snapshot.id ? <Button yellow label="진행 중인 학습 이어서 풀기" disabled={!!busy} onPress={() => { void flow.openSession(flow.path!.active_session_id!); }} /> : pathWaiting ? <Button yellow label="홈으로 돌아가기" onPress={() => router.navigate('/(tabs)')} /> : <Button yellow label={flow.path.next_action.label} disabled={!!busy || !flow.path.next_action.available} onPress={() => { void flow.advance(); }} />}</> : flow.availability?.available || flow.availability?.remediation_suggestion || flow.availability?.bank_recommendations?.items.length ? <Button yellow label={alternative ? '대체 문제로 검산하기' : flow.availability.remediation_suggestion ? '보충 학습 보기' : '비슷한 문제 풀기'} disabled={!!busy} onPress={() => { void flow.advance(); }} /> : <Text style={styles.body}>{flow.pathError || flow.availability?.reason || '다음 학습을 확인하고 있어요…'}</Text>}

          </View>}
        </>}
      </ScrollView>
      {solving && snapshot && !answerOpen && <View testID="tutor-composer" style={styles.composer}>
        <View style={styles.entryRow}><Pressable accessibilityRole="button" accessibilityLabel="풀이 사진 첨부" disabled={locked} onPress={() => setPhotoModal(true)} hitSlop={6} style={[styles.plus, locked && styles.disabled]}><Icon name="image-plus" size={20} color={colors.white} /></Pressable>
          <TextInput ref={entryInput} testID="work-entry" accessibilityLabel="다음 풀이 한 줄" multiline maxLength={10000} value={draft.entry} editable={!locked} onChangeText={entry => flow.update({ entry })} placeholder="다음 풀이 한 줄을 입력해 주세요" placeholderTextColor="#8893A9" style={[styles.input, styles.entry]} />
        </View>
        {!!draft.entry.trim() && <Text style={styles.caption}>입력 중인 줄을 힌트에 반영하려면 먼저 풀이 확인을 눌러 주세요.</Text>}
        <View style={styles.primaryActions}>
          <View style={styles.primaryAction}><Button label="풀이 확인" navy disabled={locked || !draft.entry.trim() && !steps.length} onPress={() => { void flow.send('submit'); }} /></View>
          <View style={styles.primaryAction}><Button label={hintIntent === 'hint' ? '힌트 보기' : '다음 힌트 보기'} yellow disabled={locked || !hintIntent} onPress={() => { if (hintIntent) void flow.send(hintIntent); }} /></View>
        </View>
      </View>}
    </KeyboardAvoidingView>
    {photoSourceOpen && <Sheet title="문제 사진 올리기" close={() => setPhotoSourceOpen(false)}><Button label="사진 선택" disabled={!!busy} onPress={() => { setPhotoSourceOpen(false); void selectPhoto(); }} /><Button label="사진 촬영" disabled={!!busy} onPress={() => { setPhotoSourceOpen(false); setCameraOpen(true); }} /></Sheet>}
    {cameraOpen && <CameraCaptureModal select={flow.choosePhoto} close={() => setCameraOpen(false)} />}
    {photoModal && snapshot && <WorkPhotoModal key={snapshot.id} sessionId={snapshot.id} revision={snapshot.revision} onConflict={() => { void flow.refresh(); }} onDirectEntry={() => setPhotoModal(false)} close={() => setPhotoModal(false)} apply={flow.addPhotoSteps} />}
    {snapshot && zoomSession === snapshot.id && <PhotoZoom key={snapshot.id} id={snapshot.submission_id} close={() => setZoomSession(null)} />}
    {resumeOpen && <Sheet title="이어서 풀기" close={() => setResumeOpen(false)}>{resumeLoading ? <ActivityIndicator color={colors.navy} /> : resumeError ? <Text style={styles.error}>{resumeError}</Text> : !sessions.length ? <Text style={styles.body}>아직 풀던 문제가 없어요. 새 문제를 질문해 보세요.</Text> : sessions.map(s => <Pressable key={s.id} accessibilityRole="button" disabled={!!busy} style={styles.choice} onPress={() => { setResumeOpen(false); void flow.openSession(s.id); }}><Text style={styles.caption}>{s.attempt_mode === 'review' ? '복습' : s.attempt_mode === 'independent' ? '힌트 없이 풀기' : '학습 중'}</Text><MathText text={s.target_text} /><Text style={styles.linkText}>이어서 풀기 →</Text></Pressable>)}</Sheet>}
  </View>;
  function targetsForCurrent() { return !!flow.targets && flow.submission?.latest_input?.content_text === draft.reviewText.trim(); }
}
function ReviewDetails({ items }: { items: NonNullable<ReturnType<typeof practiceReview>>['items'] }) {
  const [expanded, setExpanded] = useState(false);
  return <View>
    <Pressable accessibilityRole="button" accessibilityState={{ expanded }} onPress={() => setExpanded(value => !value)} style={styles.link}>
      <Text style={styles.small}>물음별 참고 의견 {expanded ? '접기' : '보기'}</Text>
    </Pressable>
    {expanded && <>
      <Text style={styles.body}>AI가 검토한 내용이에요. 줄별 판정은 수학 검증 결과를 따라요.</Text>
      {items.map(item => <Text key={item.id} style={styles.small}>{item.label} · {item.result}</Text>)}
    </>}
  </View>;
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
function PhotoZoom({ id, close }: { id: number; close(): void }) {
  const { width } = useWindowDimensions();
  const [source, setSource] = useState(''); const [error, setError] = useState('');
  const [scale, setScale] = useState(1); const [ratio, setRatio] = useState(1.5);
  useEffect(() => {
    const controller = new AbortController(); const reader = new FileReader();
    reader.onload = () => { if (!controller.signal.aborted && typeof reader.result === 'string') setSource(reader.result); };
    reader.onerror = () => { if (!controller.signal.aborted) setError('사진을 읽지 못했어요. 닫고 다시 열어 주세요.'); };
    questionApi.photo(id, controller.signal).then(blob => { if (!controller.signal.aborted) reader.readAsDataURL(blob); }).catch(() => { if (!controller.signal.aborted) setError('원본 사진을 불러오지 못했어요. 닫고 다시 열어 주세요.'); });
    return () => { controller.abort(); if (reader.readyState === 1) reader.abort(); };
  }, [id]);
  const imageWidth = Math.max(200, width - 40) * scale;
  return <Sheet title="원본 사진 확대" close={close}>
    <View style={styles.primaryActions}><View style={styles.primaryAction}><Button label="축소" disabled={scale <= 1} onPress={() => setScale(value => Math.max(1, value - 0.5))} /></View><View style={styles.primaryAction}><Button label="확대" disabled={scale >= 3} onPress={() => setScale(value => Math.min(3, value + 0.5))} /></View><View style={styles.primaryAction}><Button label="처음 크기" onPress={() => setScale(1)} /></View></View>
    <Text style={styles.caption}>{Math.round(scale * 100)}% · 확대한 사진을 좌우·위아래로 움직여 확인하세요.</Text>
    {error ? <Text style={styles.error}>{error}</Text> : !source ? <ActivityIndicator color={colors.navy} /> : <ScrollView horizontal><Image accessibilityLabel="확대된 원본 사진" source={{ uri: source }} resizeMode="contain" style={{ width: imageWidth, height: imageWidth / ratio }} onLoad={event => { const size = event.nativeEvent.source; if (size.width && size.height) setRatio(size.width / size.height); }} /></ScrollView>}
  </Sheet>;
}
const styles = StyleSheet.create({
  originalPanel: { paddingTop: 8, gap: 8 }, workTabs: { flexDirection: 'row', borderBottomWidth: 1, borderBottomColor: colors.border }, workTab: { flex: 1, minHeight: 46, padding: 10, alignItems: 'center', justifyContent: 'center', borderBottomWidth: 2, borderBottomColor: 'transparent' }, activeWorkTab: { borderBottomColor: colors.navy }, workTabText: { fontFamily: fonts.medium, color: colors.muted, fontSize: 14 }, activeWorkTabText: { fontFamily: fonts.bold, color: colors.navy },
  workFeedback: { gap: 12 },
  solvePage: { backgroundColor: colors.background }, solveContent: { flexGrow: 1, paddingBottom: 16 },
  newQuestion: { minHeight: 40, borderWidth: 1, borderColor: colors.yellow, borderRadius: 12, paddingHorizontal: 13, marginLeft: 10, alignItems: 'center', justifyContent: 'center' }, newQuestionText: { color: colors.yellow, fontFamily: fonts.bold, fontSize: 12 },
  problemCard: { backgroundColor: colors.white, gap: 4 }, problemHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12 }, problemLabel: { color: colors.navy, fontFamily: fonts.bold, fontSize: 12 }, problemToggle: { minHeight: 44, minWidth: 70, alignItems: 'flex-end', justifyContent: 'center' }, problemCollapsed: { maxHeight: 74, overflow: 'hidden' },
  workCard: { flexGrow: 1, minHeight: 240, backgroundColor: colors.white }, workHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10 }, workTitle: { fontFamily: fonts.bold, color: colors.navy, fontSize: 20, lineHeight: 30 }, addLine: { borderWidth: 1, borderColor: colors.border, borderRadius: 12, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  composer: { backgroundColor: colors.background, borderTopWidth: 1, borderTopColor: colors.border, paddingHorizontal: 16, paddingTop: 12, paddingBottom: 4, gap: 8 },
  primaryActions: { flexDirection: 'row', alignItems: 'stretch', gap: 10 }, primaryAction: { flex: 1 },
  secondaryActions: { flexDirection: 'row', alignItems: 'center', borderTopWidth: 1, borderTopColor: colors.border, gap: 8, paddingTop: 4 }, textAction: { flex: 1, minHeight: 44, paddingHorizontal: 4, paddingVertical: 10, alignItems: 'center', justifyContent: 'center' }, textActionText: { fontFamily: fonts.medium, color: '#42628C', fontSize: 12, lineHeight: 22, textAlign: 'center' }, actionDivider: { height: 16, width: 1, backgroundColor: colors.border },
  menuItem: { minHeight: 52, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12, borderBottomWidth: 1, borderBottomColor: colors.border, paddingVertical: 12 }, menuText: { flex: 1, fontFamily: fonts.medium, fontSize: 14, lineHeight: 23, color: colors.navy }, menuPressed: { backgroundColor: '#EFF3F9' },
  deleteStep: { minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' }, deleteStepText: { fontFamily: fonts.medium, fontSize: 12, color: colors.error },
  page: { flex: 1, backgroundColor: colors.white }, header: { backgroundColor: colors.navy, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12 }, back: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }, backText: { color: colors.white, fontSize: 24 }, headerText: { fontFamily: fonts.bold, fontSize: 14, color: colors.white },
  content: { padding: 16, paddingBottom: 32, gap: 16 }, eyebrow: { fontFamily: fonts.bold, color: '#42628C', fontSize: 11, marginTop: 8 }, title: { fontFamily: fonts.bold, color: colors.navy, fontSize: 22, lineHeight: 34, marginTop: -10, marginBottom: 10 },
  card: { borderColor: colors.border, borderWidth: 1, borderRadius: 18, padding: 18, gap: 16 }, numberCard: { borderColor: colors.border, borderWidth: 1, borderRadius: 18, padding: 18, paddingTop: 52, gap: 16, position: 'relative' }, badge: { position: 'absolute', top: 0, left: 24, height: 29, minWidth: 31, backgroundColor: colors.navy, borderBottomLeftRadius: 7, borderBottomRightRadius: 7, alignItems: 'center', justifyContent: 'center' }, badgeText: { color: colors.white, fontSize: 11, fontFamily: fonts.medium }, cardAction: { position: 'absolute', top: 12, right: 12 }, cardHeading: { minHeight: 35, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }, cardTitle: { fontFamily: fonts.bold, color: colors.navy, fontSize: 15, lineHeight: 25, flexShrink: 1 },
  body: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 23, color: colors.muted }, small: { fontFamily: fonts.medium, fontSize: 12, lineHeight: 22, color: colors.text }, caption: { fontFamily: fonts.regular, fontSize: 10, color: colors.muted, lineHeight: 19 },
  modeTabs: { backgroundColor: '#EFF3F9', padding: 4, borderRadius: 13, flexDirection: 'row', marginBottom: 8 }, mode: { flex: 1, minHeight: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 10 }, selectedMode: { backgroundColor: colors.white, elevation: 2 }, modeText: { fontFamily: fonts.medium, color: colors.text, fontSize: 13 },
  input: { borderColor: colors.border, borderWidth: 1, borderRadius: 14, paddingHorizontal: 13, paddingVertical: 12, color: colors.text, fontFamily: fonts.regular, fontSize: 14, lineHeight: 24, minHeight: 48, textAlignVertical: 'top' }, problemInput: { minHeight: 100, maxHeight: 280 }, mathBox: { padding: 16, backgroundColor: '#EFF3F9', borderRadius: 14, gap: 6 }, upload: { minHeight: 175, borderColor: '#D6DCE8', borderWidth: 1, borderStyle: 'dashed', borderRadius: 14, backgroundColor: '#F7F8FD', alignItems: 'center', justifyContent: 'center', gap: 18, padding: 14 }, uploadIcon: { color: colors.navy, fontSize: 39 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap' }, button: { minHeight: 46, borderRadius: 13, paddingHorizontal: 14, paddingVertical: 11, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.border, alignItems: 'center', justifyContent: 'center' }, yellow: { backgroundColor: colors.yellow, borderColor: colors.yellow }, navy: { backgroundColor: colors.navy, borderColor: colors.navy }, disabled: { opacity: 0.45 }, buttonText: { fontFamily: fonts.bold, color: colors.navy, fontSize: 12, lineHeight: 22, textAlign: 'center' },
  link: { minHeight: 44, justifyContent: 'center' }, linkText: { color: '#42628C', fontFamily: fonts.medium, fontSize: 11, lineHeight: 21 }, answerButton: { borderWidth: 1, borderColor: '#DDE1F3', borderRadius: 20, minHeight: 30, paddingHorizontal: 14, justifyContent: 'center' }, answerText: { fontFamily: fonts.bold, fontSize: 11, color: colors.navy }, entryRow: { flexDirection: 'row', alignItems: 'center', gap: 10 }, plus: { width: 32, height: 32, borderRadius: 16, backgroundColor: colors.navy, justifyContent: 'center', alignItems: 'center' }, plusText: { color: colors.white, fontSize: 24 }, entry: { flex: 1, maxHeight: 150 }, hint: { backgroundColor: '#FFFCEE', borderWidth: 1, borderColor: '#F4DEA1', padding: 14, borderRadius: 14, gap: 8 },
  error: { color: colors.error, fontFamily: fonts.regular, fontSize: 12, lineHeight: 22 }, errorBox: { backgroundColor: '#FFF1F3', borderRadius: 14, padding: 14, gap: 12 }, progress: { backgroundColor: '#EFF3F9', padding: 14, borderRadius: 14, flexDirection: 'row', alignItems: 'center', gap: 12 }, choice: { borderWidth: 1, borderColor: colors.border, borderRadius: 13, padding: 12, gap: 6 }, chosen: { borderColor: colors.navy, backgroundColor: '#EFF3F9' }, history: { paddingTop: 12, borderTopWidth: 1, borderTopColor: colors.border, gap: 8 }, shade: { flex: 1, justifyContent: 'flex-end', backgroundColor: '#12254C66' }, sheet: { maxHeight: '88%', backgroundColor: colors.white, borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingTop: 10, paddingBottom: 24 }, sheetHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20 },
});
