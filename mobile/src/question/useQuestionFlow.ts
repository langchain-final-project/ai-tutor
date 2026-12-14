import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { api } from '../api';
import { useSession } from '../auth/SessionProvider';
import { ApiError } from '../api/client';
import { canRetryType, createQuestionApi, questionMessage, type OcrJob, type PhotoAsset, type Submission } from './api';
import { useQuestionDraft } from './QuestionProvider';
import { startTiming, useDisplayTiming, type ClientTiming } from './clientTiming';
import { studyApi } from '../study/client';
import { selectedProblemPhoto } from './photo-recovery';
import { alternativeCurrent, emptyDraft, lastSubmitted, newId, prepareTurn, reconcilePending, retryPayload, resumeWork, reviewedPhotoLines, solvedCurrent, tombstone, type QuestionDraft } from './state';
import type { LearningAvailability, LearningPath, Step, TutorIntent, TutorSnapshot, TutorTargetChoice, TutorTargetPreview } from './types';

export const questionApi = createQuestionApi(api);
const pause = (signal: AbortSignal) => new Promise<void>((resolve, reject) => {
  if (signal.aborted) { reject(new Error('Aborted')); return; }
  const abort = () => { clearTimeout(timer); reject(new Error('Aborted')); };
  const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve(); }, 1500);
  signal.addEventListener('abort', abort, { once: true });
});
export function useQuestionFlow() {
  const {teacherName}=useSession();
  const store = useQuestionDraft(); const { draft, commit, hydrated, read: readDraft, restoreSession } = store;
  const [snapshot, setSnapshot] = useState<TutorSnapshot | null>(null);
  const [submission, setSubmission] = useState<Submission | null>(null);
  const [targets, setTargets] = useState<TutorTargetPreview | null>(null);
  const asset = draft.photoAsset ?? null;
  const [busy, setBusy] = useState(''); const lock = useRef(false);
  const [error, setError] = useState(''); const [notice, setNotice] = useState('');
  const [path, setPath] = useState<LearningPath | null>(null);
  const [availability, setAvailability] = useState<LearningAvailability | null>(null);
  const [pathError, setPathError] = useState('');
  const [clock, setClock] = useState(() => Date.now());
  const controller = useRef<AbortController | null>(null);
  const alive = useRef(true);
  const received = useRef<{ id: number; revision: number } | null>(null);
  const reviewReady = useRef<Submission | null>(null);
  const measureReview = useDisplayTiming(draft.stage === 'review' ? draft.submissionId : undefined);
  const measureTurn = useDisplayTiming(snapshot?.revision);
  const sent = useRef<{ requestId: string; timing: ClientTiming } | null>(null);
  useEffect(() => { alive.current = true; return () => { alive.current = false; controller.current?.abort(); }; }, []);
  const update = useCallback((changes: Partial<QuestionDraft>) => {
    void commit(changes).catch(e => { if (alive.current) setError(questionMessage(e)); });
  }, [commit]);
  const apply = useCallback(async (value: TutorSnapshot, restore = false) => {
    if (!alive.current) return;
    const d = readDraft();
    if (d.sessionId !== value.id || received.current?.id === value.id && received.current.revision > value.revision) return;
    received.current = { id: value.id, revision: value.revision };
    const waiting = sent.current;
    if (waiting && value.events.some(event => event.request_id === waiting.requestId)) {
      waiting.timing.step('turn');
      measureTurn(value.revision, waiting.timing);
      sent.current = null;
    }
    setSnapshot(value);
    const pending = reconcilePending(value, d.pending, d.ignoredRequestId);
    if (pending !== d.pending || (restore && !d.steps.length)) {
      const serverSteps = pending?.steps ?? lastSubmitted(value)?.steps ?? [];
      await commit({ pending, ...(restore && !d.steps.length && { steps: serverSteps }) });
    }
    if (!value.state.solved && !value.alternative_practice) { setPath(null); setAvailability(null); }
  }, [commit, readDraft, measureTurn]);
  const run = useCallback(async (label: string, task: (signal: AbortSignal) => Promise<void>) => {
    if (lock.current) return;
    lock.current = true; setBusy(label); setError(''); setNotice('');
    const c = new AbortController(); controller.current = c;
    try { await task(c.signal); }
    catch (e) { if (alive.current && !c.signal.aborted) setError(questionMessage(e)); }
    finally { if (controller.current === c) { lock.current = false; if (alive.current) setBusy(''); controller.current = null; } }
  }, []);

  useEffect(() => {
    // enterSession already received the current snapshot. Only restore a missing one.
    if (!hydrated || !draft.sessionId || received.current?.id === draft.sessionId) return;
    const c = new AbortController();
    questionApi.session(draft.sessionId, c.signal).then(s => { if (!c.signal.aborted) { setError(''); return apply(s, true); } })
      .catch(e => { if (!c.signal.aborted) setError(questionMessage(e)); });
    return () => c.abort();
  }, [hydrated, draft.sessionId, apply]);
  useEffect(() => {
    if (!hydrated || !draft.submissionId || draft.stage !== 'review') return;
    // Reuse the result just returned by the text/OCR flow, never a previous stored draft.
    const prepared = reviewReady.current;
    reviewReady.current = null;
    const c = new AbortController();
    const source = prepared?.id === draft.submissionId ? Promise.resolve(prepared)
      : questionApi.submission(draft.submissionId, c.signal);
    source.then(async s => {
      if (c.signal.aborted) return; setSubmission(s);
      if (s.latest_input?.confirmed_at) {
        const t = await questionApi.targets(s.id, c.signal); if (!c.signal.aborted) setTargets(t);
      }
    }).catch(e => { if (!c.signal.aborted) setError(questionMessage(e)); });
    return () => c.abort();
  }, [hydrated, draft.submissionId, draft.stage]);
  const waiting = snapshot?.pending_request?.status === 'running' || (draft.pending && !snapshot?.pending_request);
  const pollId = !busy && waiting ? snapshot?.id : undefined;
  useEffect(() => {
    // A live POST already returns the full snapshot; poll only while recovering a pending turn.
    if (!pollId) return;
    let polling = false; const c = new AbortController();
    const poll = async () => {
      if (polling || lock.current) return;
      setClock(Date.now()); polling = true;
      try { const s = await questionApi.session(pollId, c.signal); if (!c.signal.aborted && !lock.current) await apply(s); }
      catch (e) { if (!c.signal.aborted) setError(questionMessage(e)); }
      finally { polling = false; }
    };
    const timer = setInterval(() => { void poll(); }, 3000);
    return () => { clearInterval(timer); c.abort(); };
  }, [pollId, apply]);
  const refresh = () => run('저장된 풀이를 확인하고 있어요…', async signal => {
    const id = readDraft().sessionId;
    if (id) await apply(await questionApi.session(id, signal));
  });
  const retryableType = canRetryType(snapshot) && !draft.pending;
  const typeSessionId = retryableType ? snapshot?.id : undefined;
  const blurredSession = useRef<number | undefined>(undefined);
  useFocusEffect(useCallback(() => {
    if (!typeSessionId) return;
    const c = new AbortController();
    let reading = false;
    // Only refresh saved classification here. A forced model retry requires a tap.
    const reload = async () => {
      if (lock.current || reading) return;
      reading = true;
      try {
        const saved = await questionApi.session(typeSessionId, c.signal);
        if (!c.signal.aborted && !lock.current && saved.is_current && saved.type_match?.selected_type && !canRetryType(saved)) {
          setSnapshot(old => old?.id === saved.id && old.revision === saved.revision && old.input_version_number === saved.input_version_number
            ? { ...old, type_match: saved.type_match } : old);
        }
      } catch { /* Keep the current work and allow an explicit retry. */ }
      finally { reading = false; }
    };
    if (blurredSession.current === typeSessionId) void reload();
    const listener = AppState.addEventListener('change', state => { if (state === 'active') void reload(); });
    return () => { blurredSession.current = typeSessionId; c.abort(); listener.remove(); };
  }, [typeSessionId]));
  const retryType = () => run('문제 유형을 다시 확인하고 있어요…', async signal => {
    if (!snapshot || !retryableType || readDraft().sessionId !== snapshot.id) return;
    const updated = await questionApi.retryType(snapshot, signal);
    if (signal.aborted) return;
    await apply(updated);
    setNotice(updated.type_match?.selected_type ? '문제 유형을 확인했어요.' : '아직 유형을 확인하지 못했어요. 풀이는 계속할 수 있어요.');
  });
  const solvedSessionId = snapshot?.state.solved || snapshot?.alternative_practice ? snapshot.id : undefined;
  const sessionRevision = snapshot?.revision;
  useEffect(() => {
    if (!solvedSessionId) return;
    const c = new AbortController();
    questionApi.path(solvedSessionId, c.signal).then(p => {
      if (!c.signal.aborted) { setPath(p); setPathError(''); setAvailability(null); }
    }).catch(async e => {
      if (c.signal.aborted) return;
      if (e instanceof ApiError && e.status === 404) {
        try { const a = await questionApi.availability(solvedSessionId, c.signal); if (!c.signal.aborted) { setAvailability(a); setPath(null); setPathError(''); } }
        catch (failure) { if (!c.signal.aborted) setPathError(questionMessage(failure)); }
      } else setPathError(questionMessage(e));
    });
    return () => c.abort();
  }, [solvedSessionId, sessionRevision, snapshot?.type_match?.crosscheck?.status, snapshot?.type_match?.selected_type?.source_topic_code]);

  const enterSession = useCallback(async (value: TutorSnapshot, signal?: AbortSignal) => {
    const pathId = value.learning_context?.path_id;
    let selectedPath: LearningPath | null = null;
    if (typeof pathId === 'number') {
      selectedPath = await studyApi.adopt(await studyApi.getPath(pathId, signal), signal);
      value = await questionApi.session(value.id, signal);
    }
    if (!alive.current || signal?.aborted) return;
    const current = readDraft();
    const saved = current.sessionId === value.id ? current : await restoreSession(value.id) ?? current;
    if (!alive.current || signal?.aborted) return;
    const work = resumeWork(saved, value);
    // Preserve the server steps formerly supplied by the redundant restore request.
    if (!work.steps.length) work.steps = work.pending?.steps ?? lastSubmitted(value)?.steps ?? [];
    sent.current = null;
    received.current = { id: value.id, revision: value.revision };
    const savedDraft = commit({ stage: 'solve', sessionId: value.id, submissionId: value.submission_id, mode: value.input_kind,
      reviewText: value.source_text, targetText: value.target_text, ...work, jobId: undefined,
      photoAsset: current.submissionId === value.submission_id ? current.photoAsset : undefined });
    setSnapshot(value); setTargets(null); setPath(selectedPath); setAvailability(null);
    await savedDraft;
  }, [commit, readDraft, restoreSession]);
  const openSession = useCallback((id: number) => {
    // A saved request remains in its session archive while another problem is opened.
    controller.current?.abort(); lock.current = false;
    return run('풀던 문제를 불러오고 있어요…', async signal => { await enterSession(await questionApi.session(id, signal), signal); });
  }, [run, enterSession]);
  const choosePhoto = async (photo: PhotoAsset) => {
    if (lock.current) return;
    if ((photo.fileSize ?? 0) > 30 * 1024 * 1024) { setError('사진은 30MB 이하로 선택해 주세요.'); return; }
    const selected = selectedProblemPhoto(readDraft(), photo);
    setSubmission(null); setTargets(null); setError('');
    await commit(selected);
  };
  const textReview = () => run('문제 내용을 저장하고 있어요…', async signal => {
    const d = readDraft(); if (!d.text.trim()) return;
    const s = d.submissionId ? await questionApi.submission(d.submissionId, signal) : await questionApi.createText(d.text.trim(), signal);
    if (signal.aborted) return; setSubmission(s); setTargets(null);
    reviewReady.current = s;
    await commit({ submissionId: s.id, reviewText: d.text.trim(), stage: 'review', mode: 'text', targetText: '', choiceId: undefined });
  });
  const recognize = () => run('문제 사진을 인식하고 있어요…', async signal => {
    const trace = startTiming('ocr');
    const d = readDraft();
    let s = d.submissionId ? await questionApi.submission(d.submissionId, signal) : null;
    if (!s) {
      if (!asset) throw new Error('인식할 문제 사진을 선택해 주세요.');
      setBusy('문제 사진을 올리고 있어요…');
      s = await questionApi.upload(asset, signal); if (signal.aborted) return;
      setSubmission(s); await commit({ submissionId: s.id });
      const warnings = s.photo_quality?.warnings.map(w => w.message).join('\n'); if (warnings) setNotice(warnings);
    }
    trace.step(d.submissionId ? 'prepare' : 'upload');
    let job: OcrJob = d.jobId ? await questionApi.ocr(d.jobId, signal) : await questionApi.startOcr(s.id, signal);
    await commit({ jobId: job.id });
    const until = Date.now() + 15 * 60 * 1000;
    while (job.status === 'queued' || job.status === 'running') {
      if (Date.now() > until) throw new Error('인식 시간이 길어지고 있어요. 잠시 후 같은 인식 결과를 다시 확인해 주세요.');
      setBusy(job.status === 'queued' ? '문제 인식을 기다리고 있어요…' : '사진에서 문제와 수식을 읽고 있어요…');
      await pause(signal); job = await questionApi.ocr(job.id, signal);
    }
    if (job.status === 'failed') { await commit({ jobId: undefined }); throw new Error(job.error_message || '문제를 인식하지 못했어요. 사진을 바꾸거나 다시 시도해 주세요.'); }
    trace.step('ocr');
    s = await questionApi.submission(s.id, signal);
    if (!s.latest_input?.content_text.trim()) throw new Error('인식한 문제 내용이 비어 있어요. 사진을 다시 선택해 주세요.');
    if (signal.aborted) return;
    trace.step('fetch');
    measureReview(s.id, trace);
    reviewReady.current = s;
    setSubmission(s); setTargets(null);
    await commit({ stage: 'review', reviewText: s.latest_input.content_text, targetText: '', choiceId: undefined, jobId: undefined });
  });
  const confirm = () => run('확인한 문제로 풀이를 준비하고 있어요…', async signal => {
    const d = readDraft(); if (!d.submissionId || !d.reviewText.trim()) return;
    let s = await questionApi.submission(d.submissionId, signal);
    if (!s.latest_input?.confirmed_at || s.latest_input.content_text !== d.reviewText.trim()) {
      s = await questionApi.confirm(s, d.reviewText.trim(), signal);
    }
    if (signal.aborted) return; setSubmission(s);
    const t = await questionApi.targets(s.id, signal);
    if (t.input_version_number !== s.latest_input?.version_number || t.submission_id !== s.id) throw new ApiError(409, null);
    setTargets(t);
    const choice = t.choices.find(c => c.id === d.choiceId);
    if (t.status === 'selection_required' && !choice) { setNotice('여러 소문항이 있어요. 이번에 풀 문제를 아래에서 선택해 주세요.'); return; }
    const target = choice?.target_text ?? t.normalized_text ?? s.latest_input!.content_text;
    const value = await questionApi.start(s, target, choice?.id, signal);
    if (!signal.aborted) await enterSession(value, signal);
  });
  const chooseTarget = (choice: TutorTargetChoice) => run('선택한 소문항을 준비하고 있어요…', async signal => {
    if (!snapshot?.is_current) return;
    const s = await questionApi.submission(snapshot.submission_id, signal);
    const value = await questionApi.start(s, choice.target_text, choice.id, signal);
    if (!signal.aborted) await enterSession(value, signal);
  });
  const send = (intent: TutorIntent, retry = false, question = false) => run(intent === 'answer' ? '정답과 풀이를 준비하고 있어요…' : `${teacherName} 선생님이 풀이를 확인하고 있어요…`, async signal => {
    const trace = startTiming(intent);
    const d = readDraft();
    if (!snapshot || !snapshot.is_current || snapshot.can_submit === false) throw new Error('현재 문제의 최신 풀이 상태를 먼저 확인해 주세요.');
    if (!retry && d.pending) throw new Error('이전 요청의 저장 상태를 먼저 확인해 주세요.');
    const body = retry ? d.pending : prepareTurn(snapshot, d, intent, question);
    if (!body) return;
    // Save the exact request before sending it. Retry always reuses this request ID and revision.
    await commit({ pending: body, steps: body.steps, ...(intent !== 'answer' && !retry && { entry: '' }), ...(question && { followUp: '' }) });
    if (signal.aborted) return;
    trace.step('prepare');
    sent.current = { requestId: body.request_id, timing: trace };
    try { const value = await questionApi.turn(snapshot.id, retry ? retryPayload(snapshot, body) : body, signal); if (!signal.aborted) await apply(value); }
    catch (e) {
      if (!signal.aborted) {
        try { const value = await questionApi.session(snapshot.id, signal); await apply(value); if (value.events.some(x => x.request_id === body.request_id)) return; } catch { /* Preserve the same pending request for explicit retry. */ }
      }
      throw e;
    }
  });
  const discardFailed = () => {
    if (running || lock.current) return;
    const pending = readDraft().pending;
    update({ ...(pending?.student_text && { followUp: pending.student_text }), ignoredRequestId: pending?.request_id, pending: null }); setError('');
  };
  const advance = () => run('다음 학습을 준비하고 있어요…', async signal => {
    const d = readDraft();
    const alternative = alternativeCurrent(snapshot, d);
    if (!snapshot || d.pending || (!alternative && !solvedCurrent(snapshot, d.steps, d.entry))) return;
    if (path?.next_action.alternative_practice) {
      if (!alternative || path.active_session_id !== snapshot.id || !path.next_action.available) return;
      const next = await questionApi.next(path, signal);
      if (signal.aborted) return;
      setPath(next);
      if (next.active_session_id && next.active_session_id !== snapshot.id)
        await enterSession(await questionApi.session(next.active_session_id, signal), signal);
      return;
    }
    const bankId = availability?.bank_recommendations?.items[0]?.question_id;
    if (!path && bankId) {
      const opened = await questionApi.openBank(snapshot.id, bankId, signal);
      if (opened.session_id) await enterSession(await questionApi.session(opened.session_id, signal), signal);
      else if (opened.review_required) {
        const source = await questionApi.submission(opened.submission_id, signal);
        if (signal.aborted) return;
        reviewReady.current = source;
        setSubmission(source); setTargets(null); setSnapshot(null); setAvailability(null);
        await commit({ ...emptyDraft(), stage: 'review', submissionId: source.id, mode: source.input_kind,
          reviewText: source.latest_input?.content_text ?? '', origin: d.origin });
      } else throw new Error('다음 문제를 준비하지 못했어요. 다시 확인해 주세요.');
      return;
    }
    const opened = path ? await studyApi.openPath(path.id, signal) : await studyApi.startSource(snapshot.id, !!availability?.remediation_suggestion, signal);
    if (signal.aborted) return;
    setPath(opened.path);
    if (opened.sessionId && opened.sessionId !== snapshot.id) await enterSession(await questionApi.session(opened.sessionId, signal), signal);
  });
  const reset = useCallback(async (fresh = false) => {
    // Session-specific drafts were saved on every commit. Stop local work only;
    // an already submitted server request can be recovered through Continue.
    if (fresh) { controller.current?.abort(); controller.current = null; lock.current = false; setBusy(''); }
    if (lock.current) return;
    received.current = null; sent.current = null; reviewReady.current = null;
    setSnapshot(null); setSubmission(null); setTargets(null); setError(''); setNotice(''); setPath(null); setAvailability(null);
    await commit(emptyDraft());
  }, [commit]);
  const serverPending = snapshot?.pending_request;
  const running = serverPending?.status === 'running' && (!serverPending.lease_expires_at || serverPending.lease_expires_at * 1000 > clock);
  return { ...store, update, snapshot, submission, targets, asset, busy, error, notice, path, availability, pathError,
    running, locked: !!busy || !!draft.pending || !!running || !snapshot?.is_current || snapshot.can_submit === false,
    setError, setNotice, retryType, retryableType, run, choosePhoto, textReview, recognize, confirm, chooseTarget, send, sendFollowUp: () => send('more_help', false, true), openSession, refresh, discardFailed, advance, reset,
    preparePhoto: () => commit({ photoRequestedAt: Date.now(), photoRecovered: undefined, photoRecoveryNotice: undefined }),
    finishPhoto: () => commit({ photoRequestedAt: undefined }),
    deleteStep: (id: string) => update({ steps: tombstone(readDraft().steps, id) }),
    addPhotoSteps: async (sessionId: number, revision: number, lines: Step[]) => {
      const reviewed = reviewedPhotoLines(lines);
      if (!reviewed) throw new Error('판독이 필요한 줄을 확인한 뒤 다시 시도해 주세요.');
      const latest = await questionApi.session(sessionId);
      const d = readDraft();
      if (!alive.current || d.sessionId !== sessionId) throw new ApiError(409, '풀이가 바뀌었어요.');
      if (latest.revision !== revision || !latest.is_current || latest.can_submit === false || latest.pending_request?.status === 'running'
          || (received.current?.id === sessionId && received.current.revision > revision)) {
        await apply(latest);
        throw new ApiError(409, '풀이가 바뀌었어요.');
      }
      // Local storage errors may leave the last merge on screen. Replace this photo's rows on retry.
      const next = [...d.steps];
      if (d.entry.trim()) next.push({ id: newId(), text: d.entry.trim(), state: 'active' });
      for (const row of reviewed) {
        const pos = next.findIndex(old => old.id === row.id);
        if (pos < 0) next.push(row);
        else next[pos] = row;
      }
      if (next.length > 100 || next.reduce((n, s) => n + s.text.length, 0) > 24000) throw new Error('풀이가 100줄, 24000자를 넘지 않도록 정리해 주세요.');
      await commit({ steps: next, entry: '' });
    },
  };
}
