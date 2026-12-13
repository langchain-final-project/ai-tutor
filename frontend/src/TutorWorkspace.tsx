import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "./auth";
import { solutionApi } from "./api/solutionFlow";
import type { Step, Submission } from "./api/solutionFlow";
import { tutorApi, tutorMessage } from "./api/tutorSession";
import type { TutorEvent, TutorIntent, TutorSnapshot, TutorTargetChoice, TutorTargetPreview, TutorTurn, TutorTypeOption, TypeMatch } from "./api/tutorSession";
import { readableTextPreview } from './content-display';
import { TutorText } from "./components/TutorText";
import { VisualDiagnosisDetails } from "./components/VisualDiagnosisDetails";
import { ProblemConditions } from "./components/ProblemConditions";
import { reviewTextDisplayParts } from "./utils/reviewDisplay";
import { TutorVisualAnswer } from "./components/TutorVisualAnswer";
import { TutorHandwritingPad } from "./components/TutorHandwritingPad";
import type { TutorHandwritingPadHandle } from "./components/TutorHandwritingPad";
import type { NotebookPage } from "./api/tutorSession";
import { TutorWorkPhoto } from "./components/TutorWorkPhoto";
import { TutorVoiceQuestion } from "./components/TutorVoiceQuestion";
import { drawingSummary, isDrawingStep } from "./tutor-drawing";
import { currentAiReview, tutorStepFeedback } from "./tutor-step-feedback";
import { LearningPathList, LearningPathPanel } from "./LearningPathPanel";
import "./tutor-workspace.css";
import "./web-question.css";
import { MathPad } from "./components/MathPad";
import { StudentIcon } from "./StudentIcon";
import { ProblemReviewPage } from "./ProblemReviewPage";
import { QuestionDialog } from "./QuestionDialog";
import { prepareWebTurn, matchingResponse, verifiedWebWork, reviewedWebCompletion, readQuestionEntry, savedWebAnswer, guidanceKind, nextHintIntent, writtenWork, sameWork } from "./web-question-state";
import { studyTutorHref, studyListHref, type StudyOrigin } from "./web-study-navigation";
import "./web-study.css";
import { homeApi } from "./student-home-api";
import { webAccountApi } from "./web-account-api";
import { startTiming, useDisplayTiming, type ClientTiming } from "./utils/clientTiming";

type Props = { sessionId: string | null; sourceSubmissionId: string | null; loginUrl: string; userId: string; origin?: StudyOrigin; freshStart?: boolean };
type Draft = { steps: Step[]; studentText: string; inputMode?: "handwriting" | "keyboard" };
type Pending = { body: TutorTurn; startedAt: number };
type TypedSubmission = Submission & { type_match?: TypeMatch | null };
const newStep = (): Step => ({ id: crypto.randomUUID(), text: "", state: "active" });
const finalAnswerPrefix = /^\s*(?:정답|답)\s*(?:은\s*)?[:：=]\s*/;
const maxStepLength = 10000;
const numericId = (value: string | null) => value && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;
const intentLabel: Record<TutorIntent, string> = { hint: "첫 힌트", submit: "풀이 확인과 도움", more_help: "질문·추가 도움", answer: "답·해설 보기" };
const metricLabels: Record<string, string> = {
  model_request_seconds: "모델 요청 → 응답 수신 (초)", turn_wall_seconds: "튜터 처리 (저장 제외, 초)", request_seconds: "이전 모델 요청 시간 (초)",
  generation_calls: "모델 생성 호출 수", model_queue_seconds: "모델 대기 시간 (초)", unreported_calls: "토큰 미보고 호출 수",
  input_tokens: "입력 토큰", output_tokens: "출력 토큰",
  prompt_tokens: "입력 토큰", completion_tokens: "출력 토큰", prompt_eval_count: "입력 토큰", eval_count: "출력 토큰",
};

function readStored<T>(key: string): T | null {
  try { const value = sessionStorage.getItem(key); return value ? JSON.parse(value) as T : null; } catch { return null; }
}
function store(key: string, value: unknown) {
  try { if (value === null) sessionStorage.removeItem(key); else sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* 저장 공간이 없어도 서버 기록은 유지된다. */ }
}
function timeLabel(value: string) {
  const date = new Date(value.includes("T") ? value : `${value.replace(" ", "T")}Z`);
  return Number.isNaN(date.getTime()) ? "저장된 기록" : date.toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
function TypeReference({ match }: { match?: TypeMatch | null }) {
  if (!match) return null;
  if (match.crosscheck && !['agreed','corrected'].includes(match.crosscheck.status)) {
    return <div className="tutor-type-reference">
      <strong>{match.crosscheck.status === "pending" ? "유형 확인 중" : "유형 연결 보류"}</strong>
      {match.crosscheck.observation && <p>문제에서 확인한 개념: {match.crosscheck.observation.concept_name}</p>}
      <p>{match.reasons?.[0] || "본문과 그림으로 학습 유형을 확인하고 있어요."}</p>
      <p className="solution-help">문제 풀이는 계속할 수 있어요. 유형이 확인되면 같은 유형의 추천·복습을 연결해요.</p>
    </div>;
  }
  const names = match.selected_type ? [match.selected_type.source_topic_name] : match.candidates?.slice(0, 3).map((item) => item.source_topic_name) ?? [];
  return <div className="tutor-type-reference">
    <strong>{match.method === "manual" ? "직접 선택한 참고 유형" : match.selected_type ? "학습 참고 유형" : "유형 후보 · 확인 필요"}</strong>
    <p>{names.length ? names.join(" · ") : "현재 연결된 단원에서 유형을 확인하지 못했어요."}</p>
    <p className="solution-help">유형은 도움을 위한 참고 정보예요. 풀이의 정오 판정과는 구분해요.</p>
    {!match.selected_type && <p className="solution-help">유형을 자동으로 정하지 못했어요. 새 튜터를 시작할 때 ‘단원과 유형 직접 선택’에서 고르거나, 선택 없이 이어갈 수 있어요.</p>}
  </div>;
}
function TargetChoices({ choices, selectedId, disabled, onSelect }: {
  choices: TutorTargetChoice[]; selectedId?: string | null; disabled: boolean; onSelect: (choice: TutorTargetChoice) => void;
}) {
  return <div className="tutor-target-choices" role="group" aria-label="이번에 풀 소문항 선택">{choices.map((choice) =>
    <button key={choice.id} type="button" className="solution-button is-secondary" disabled={disabled}
      aria-pressed={selectedId === choice.id} onClick={() => onSelect(choice)}>
      <strong>{choice.label}</strong><TutorText text={choice.display_text} inline />
    </button>)}</div>;
}
function TutorTypePicker({ value, onChange, disabled }: {
  value: TutorTypeOption | null; onChange: (type: TutorTypeOption | null) => void; disabled: boolean;
}) {
  const [options, setOptions] = useState<TutorTypeOption[] | null>(null);
  const [grade, setGrade] = useState(value?.grade ?? 0);
  const [semester, setSemester] = useState(value?.semester ?? 0);
  const [unit, setUnit] = useState(value?.unit_code ?? "");
  const [open, setOpen] = useState(false);
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!open || options) return;
    const controller = new AbortController();
    setError(false);
    tutorApi.types(controller.signal).then(setOptions).catch(() => {
      if (!controller.signal.aborted) setError(true);
    });
    return () => controller.abort();
  }, [open, options]);
  const termOptions = options?.filter((item) => item.grade === grade && item.semester === semester) ?? [];
  const units = new Map(termOptions.map((item) => [item.unit_code, item.unit_name]));
  const unitOptions = termOptions.filter((item) => item.unit_code === unit);
  return <details className="tutor-details" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>단원과 유형 직접 선택{value ? ` · ${value.source_topic_name}` : " (선택 사항)"}</summary>
    {error ? <p role="status">유형 목록을 불러오지 못했어요. 접었다 다시 열거나 유형 선택 없이 시작할 수 있어요.</p> :
      !options ? <p role="status">유형 목록을 불러오고 있어요…</p> :
        <div className="solution-form">
          <label className="solution-label">학년<select className="solution-input" value={grade} disabled={disabled}
            onChange={(event) => { setGrade(Number(event.target.value)); setSemester(0); setUnit(""); onChange(null); }}>
            <option value={0}>학년 선택</option>
            {[...new Set(options.map((item) => item.grade))].map((number) =>
              <option key={number} value={number}>중{number}</option>)}
          </select></label>
          {grade > 0 && <label className="solution-label">학기<select className="solution-input" value={semester} disabled={disabled}
            onChange={(event) => { setSemester(Number(event.target.value)); setUnit(""); onChange(null); }}>
            <option value={0}>학기 선택</option>
            {[...new Set(options.filter((item) => item.grade === grade).map((item) => item.semester))].map((number) =>
              <option key={number} value={number}>{number}학기</option>)}
          </select></label>}
          {semester > 0 && <label className="solution-label">단원<select className="solution-input" value={unit} disabled={disabled}
            onChange={(event) => { setUnit(event.target.value); onChange(null); }}>
            <option value="">단원 선택</option>
            {[...units].map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select></label>}
          {unit && <label className="solution-label">유형<select className="solution-input" value={value?.source_topic_code ?? ""} disabled={disabled}
            onChange={(event) => onChange(unitOptions.find((item) => item.source_topic_code === event.target.value) ?? null)}>
            <option value="">유형 선택 없이 시작</option>
            {unitOptions.map((item) =>
              <option key={item.source_topic_code} value={item.source_topic_code}>{item.source_topic_name}</option>)}
          </select></label>}
        </div>}
  </details>;
}
async function readSource(id: number, signal?: AbortSignal) {
  const submission = await solutionApi.get(id, signal);
  if (!submission.latest_input) return { submission, preview: null };
  const preview = await tutorApi.targets(id, signal);
  // 원문과 선택 후보가 같은 입력 버전일 때만 함께 사용한다.
  if (preview.submission_id !== submission.id || preview.input_version_number !== submission.latest_input?.version_number) throw new ApiError(409, null);
  return { submission, preview };
}
function verdict(event: TutorEvent, assessmentSubmission: boolean) {
  const value = event.response.verification;
  if (event.response.reason === "assessment_requires_submission") return { label: "", tone: "" };
  if (event.response.action === "select_target") return { label: "풀 소문항을 선택해 주세요", tone: "is-warning" };
  if (event.response.action === "ask_confirmation" || value?.action === "ask_confirmation") return { label: "입력 확인 필요", tone: "is-warning" };
  if (value?.completion === "no_work" || event.response.visual_review?.completion === "no_work") return { label: "", tone: "" };
  if (event.response.visual_review) return { label: "AI 풀이 검토 · 자동 검증과 구분", tone: "is-warning" };
  if (!value || value.action === "unsupported") return {
    label: event.response.model && event.response.action !== "request_attempt" ? "판정 보류 · 모델 안내" : "판정 보류", tone: "is-warning",
  };
  const reason = assessmentSubmission ? undefined : value.reason_code;
  if (reason === "word_setup_required" || reason === "word_setup_unreadable") {
    return { label: "첫 식을 확인해 주세요", tone: "is-warning" };
  }
  if (reason?.startsWith("word_setup_")) return { label: "문장과 첫 식을 다시 비교해 주세요", tone: "is-error" };
  if (reason === "word_answer_required") return { label: "문제에서 묻는 답을 적어 주세요", tone: "is-warning" };
  if (reason === "word_answer_mismatch") return { label: "마지막 답을 다시 확인해 주세요", tone: "is-error" };
  if (value.judgement === "incorrect") return { label: "다시 확인할 풀이가 있어요", tone: "is-error" };
  if (value.judgement === "correct" && value.completion === "complete") return { label: "지원 범위에서 정답 확인", tone: "is-success" };
  if (value.judgement === "correct") return { label: "여기까지 유효한 풀이예요", tone: "" };
  return { label: "판정 보류 · 확인이 필요해요", tone: "is-warning" };
}

// 풀이 판정과 별도로, 당시 튜터가 실제로 제공한 응답을 표시한다.
const responseLabels: Record<string, string> = {
  tutor_complete: "이번 문제 튜터링 완료",
  check_understanding: "개념 확인 질문",
  first_hint: "풀이 시작 힌트", scaffold: "추가 도움", error_hint: "오류를 고치는 힌트",
  work_confirmation: "풀이 확인", next_step: "다음 풀이 안내", guide: "풀이 안내", answer: "답과 해설", request_attempt: "다음 시도",
  ai_review: "AI 풀이 검토",
};

export function TutorWorkspace({ sessionId, sourceSubmissionId, loginUrl, userId, origin, freshStart = false }: Props) {
  const id = numericId(sessionId);
  const sourceId = numericId(sourceSubmissionId);
  const storagePrefix = `didgo:tutor:${userId}:${id ?? "new"}`;
  const [savedEntry] = useState(() => readQuestionEntry(readStored(`${storagePrefix}:entry`), freshStart));
  const [snapshot, setSnapshot] = useState<TutorSnapshot | null>(null);
  const [sessions, setSessions] = useState<TutorSnapshot[]>([]);
  const [questions, setQuestions] = useState<Submission[]>([]);
  const [source, setSource] = useState<TypedSubmission | null>(null);
  const [selectedSource, setSelectedSource] = useState(sourceId !== null ? String(sourceId) : savedEntry.sourceId ? String(savedEntry.sourceId) : "");
  const [sourceLoading, setSourceLoading] = useState(false);
  const [targetPreview, setTargetPreview] = useState<TutorTargetPreview | null>(null);
  const [choosingNewTarget, setChoosingNewTarget] = useState(false);
  const [question, setQuestion] = useState(savedEntry.question);
  const [mode, setMode] = useState<"photo" | "text">(savedEntry.mode);
  const [reviewingInput, setReviewingInput] = useState(sourceId !== null || savedEntry.reviewingInput === true);
  const [entry, setEntry] = useState("");
  const [answerOpen, setAnswerOpen] = useState(false);
  const [photoOpen, setPhotoOpen] = useState(false);
  const [mathOpen, setMathOpen] = useState(false);
  const [limitedRecords, setLimitedRecords] = useState(false);
  const [photoError, setPhotoError] = useState("");
  const [inputPhotoBusy, setInputPhotoBusy] = useState(false);
  const [teacherName, setTeacherName] = useState("딛고");
  const [target, setTarget] = useState("");
  const [choiceId, setChoiceId] = useState<string | null>(null);
  const [manualType, setManualType] = useState<TutorTypeOption | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [steps, setSteps] = useState<Step[]>([newStep()]);
  const [photoSteps, setPhotoSteps] = useState<Step[] | null>(null);
  const [readingPhoto, setReadingPhoto] = useState(false);
  const [inputMode, setInputMode] = useState<"handwriting" | "keyboard">("handwriting");
  const [padDirty, setPadDirty] = useState(false);
  const [padCollapsed, setPadCollapsed] = useState(false);
  const collapseAfterReview = useRef<{sessionId:number;requestId:string}|null>(null);
  const feedbackAnchor = useRef<HTMLDivElement | null>(null);
  const padRef = useRef<TutorHandwritingPadHandle>(null);
  const [studentText, setStudentText] = useState("");
  const [voiceBusy, setVoiceBusy] = useState(false);
  const questionDetails = useRef<HTMLDetailsElement>(null);
  const [retry, setRetry] = useState<Pending | null>(null);
  const [loading, setLoading] = useState(sessionId !== null || sourceSubmissionId !== null || !!savedEntry.sourceId);
  const [recordsLoading, setRecordsLoading] = useState(id === null);
  const [recordsError, setRecordsError] = useState("");
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [clock, setClock] = useState(Date.now());
  const [arrival, setArrival] = useState<number | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const measureTurn = useDisplayTiming(snapshot?.revision);
  const sent = useRef<{ requestId: string; timing: ClientTiming } | null>(null);
  const sessionRead = useRef<AbortController | null>(null);
  const alive = useRef(false);
  const busy = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const hydrated = useRef(false);
  const responseAnchor = useRef<HTMLDivElement | null>(null);
  const correctedNotebookText = useRef(false);
  const sourceRequest = useRef(0);
  const recordsRequest = useRef(0);

  function fail(reason: unknown) {
    if (!alive.current || reason instanceof Error && reason.name === "AbortError") return;
    if (reason instanceof ApiError && reason.status === 401) { location.replace(loginUrl); return; }
    setError(tutorMessage(reason));
  }
  function apply(value: TutorSnapshot, keepDraft: boolean) {
    if (value.id !== snapshot?.id) {
      correctedNotebookText.current = value.events.at(-1)?.work_input_mode === 'keyboard';
      setPadCollapsed(false);
    }
    const waiting = sent.current;
    if (waiting && value.events.some(event => event.request_id === waiting.requestId)) {
      waiting.timing.step("turn");
      measureTurn(value.revision, waiting.timing);
      sent.current = null;
    }
    setSnapshot(value);
    const collapse = collapseAfterReview.current;
    if (collapse?.sessionId === value.id && value.events.some(event => event.request_id === collapse.requestId)) {
      setPadCollapsed(true);
      collapseAfterReview.current = null;
      window.requestAnimationFrame(() => feedbackAnchor.current?.scrollIntoView({behavior:'smooth',block:'start'}));
    } else if (collapse?.sessionId === value.id && value.pending_request?.request_id === collapse.requestId
               && value.pending_request.status === 'failed') {
      setPadCollapsed(false);
    }
    if (value.state.session_end?.reason === "student") {
      setSteps(value.state.last_steps?.length ? value.state.last_steps : [newStep()]);
      setStudentText(value.state.last_student_text ?? ""); setEntry("");
      setInputMode(value.state.session_end.work_input_mode ?? (value.state.last_notebook ? "handwriting" : "keyboard"));
      setRetry(null); setPhotoSteps(null); setPadDirty(false);
      store(`${storagePrefix}:pending`, null); store(`${storagePrefix}:draft`, null);
      store(`${storagePrefix}:notebook`, null);
      return;
    }
    let stored = readStored<Pending>(`${storagePrefix}:pending`);
    const serverPending = value.pending_request;
    const ignored = readStored<string>(`${storagePrefix}:ignored`);
    if (!stored && serverPending?.request_id !== ignored && serverPending?.intent && serverPending.expected_revision !== undefined && serverPending.status !== "stale") {
      stored = { body: {
        request_id: serverPending.request_id, expected_revision: serverPending.expected_revision,
        intent: serverPending.intent, student_text: serverPending.student_text ?? "", steps: serverPending.steps ?? [],
        ...(serverPending.notebook ? {notebook: serverPending.notebook} : {}),
        ...(serverPending.notebook_ref ? {notebook_ref: serverPending.notebook_ref} : {}),
        ...(serverPending.notebook_reset ? {notebook_reset: true} : {}),
        ...(serverPending.work_input_mode ? {work_input_mode: serverPending.work_input_mode} : {}),
        ...(serverPending.schedule_review ? {schedule_review: true} : {}),
      }, startedAt: Date.now() };
      store(`${storagePrefix}:pending`, stored);
    }
    const pendingId = stored?.body.request_id;
    if (pendingId && value.events?.some((event) => event.request_id === pendingId)) {
      store(`${storagePrefix}:pending`, null); stored = null; setRetry(null);
    } else if (stored && value.revision > stored.body.expected_revision && value.pending_request?.status !== "running") {
      // 다른 요청이 먼저 저장됐으면 입력은 남기고 오래된 요청 키만 해제한다.
      store(`${storagePrefix}:pending`, null); stored = null; setRetry(null);
    } else setRetry(stored);
    if (!keepDraft) {
      const draft = readStored<Draft & { entry?: string }>(`${storagePrefix}:draft`);
      const last = [...(value.events ?? [])].reverse().find((event) => event.intent === "submit");
      // 이 브라우저의 초안을 우선하고, 없으면 아직 저장되지 않은 요청의 입력을 복원한다.
      const pendingDraft = stored?.body.expected_revision === value.revision ? {
        steps: stored.body.steps, studentText: stored.body.student_text,
      } : null;
      const restored = draft ?? pendingDraft ?? { steps: last?.steps ?? [], studentText: last?.student_text ?? "" };
      setSteps(restored.steps?.length ? restored.steps : [newStep()]);
      setStudentText(restored.studentText ?? "");
      setEntry(draft?.entry ?? "");
      setInputMode(draft?.inputMode ?? "handwriting");
    }
  }
  async function loadRecords(signal = controller.current?.signal) {
    const request = ++recordsRequest.current;
    const current = () => alive.current && !signal?.aborted && request === recordsRequest.current;
    setRecordsLoading(true); setRecordsError("");
    try {
      const [records, submissions] = await Promise.all([homeApi.records(signal), solutionApi.list(signal)]);
      if (!current()) return;
      setSessions(records.sessions); setQuestions(submissions); setLimitedRecords(records.limited);
    } catch (reason) {
      if (!current()) return;
      if (reason instanceof ApiError && reason.status === 401) { fail(reason); return; }
      setRecordsError("저장된 기록을 불러오지 못했어요. 새 문제는 계속 입력할 수 있어요.");
    } finally {
      if (current()) setRecordsLoading(false);
    }
  }
  function cancelSessionRead() {
    sessionRead.current?.abort();
    sessionRead.current = null;
  }
  async function load(keepDraft = true) {
    // A manual refresh and the recovery timer can race on slow connections.
    if (id !== null && sessionRead.current) return;
    const read = id === null ? null : new AbortController();
    sessionRead.current = read;
    const signal = read?.signal ?? controller.current?.signal;
    try {
      if (sessionId !== null && id === null) throw new ApiError(404, null);
      if (id !== null) {
        const value = await tutorApi.get(id, signal);
        if (alive.current && !signal?.aborted) apply(value, keepDraft);
      }
      else {
        // 새 문제 입력과 선택한 원문 복원은 기록 목록을 기다리지 않는다.
        void loadRecords(signal);
        if (sourceSubmissionId !== null || savedEntry.sourceId) {
          const restoredSourceId = sourceSubmissionId !== null ? sourceId : savedEntry.sourceId ?? null;
          if (restoredSourceId === null) throw new ApiError(404, null);
          const { submission: value, preview } = await readSource(restoredSourceId, signal);
          if (!alive.current) return;
          setSelectedSource(String(value.id)); setSource(value); setTargetPreview(preview); setMode(value.input_kind === "photo" ? "photo" : "text"); setReviewingInput(true);
          setTarget(preview?.normalized_text ?? ""); setConfirmed(false); setChoiceId(null); setManualType(null);
        }
      }
    } catch (reason) { if (!signal?.aborted) fail(reason); }
    finally {
      if (sessionRead.current === read) sessionRead.current = null;
      if (alive.current && !signal?.aborted) { setLoading(false); hydrated.current = true; }
    }
  }
  useEffect(() => {
    alive.current = true; controller.current = new AbortController();
    void load(false);
    return () => { alive.current = false; sourceRequest.current += 1; cancelSessionRead(); controller.current?.abort(); };
  }, [id, sourceId]);
  useEffect(() => {
    if (id !== null && hydrated.current) store(`${storagePrefix}:draft`, { steps, studentText, entry, inputMode });
  }, [steps, studentText, entry, inputMode, id, storagePrefix]);
  useEffect(() => { if (id === null) store(`${storagePrefix}:entry`, { question, mode, reviewingInput, sourceId: source?.id ?? numericId(selectedSource) ?? undefined }); }, [id, question, mode, reviewingInput, source?.id, selectedSource, storagePrefix]);
  useEffect(() => {
    let current: AbortController | undefined;
    const refresh = () => {
      current?.abort(); const c = new AbortController(); current = c;
      webAccountApi.preferences(c.signal).then(value => { if (!c.signal.aborted) setTeacherName(value.teacher_name); }).catch(() => {});
    };
    const visible = () => { if (!document.hidden) refresh(); };
    refresh(); window.addEventListener("didgo-preferences-changed", refresh); window.addEventListener("focus", visible);
    return () => { current?.abort(); window.removeEventListener("didgo-preferences-changed", refresh); window.removeEventListener("focus", visible); };
  }, [userId]);
  // A review approved in a second tab/device does not change the tutor revision.
  // Read only the saved projection on focus. Never re-run a model or replace drafts.
  const reviewStatus = snapshot?.type_match?.crosscheck?.status;
  useEffect(() => {
    if (!id || !reviewStatus || ['agreed', 'corrected'].includes(reviewStatus)) return;
    let read: AbortController | undefined;
    const refresh = async () => {
      if (busy.current || read || document.hidden) return;
      const controller = new AbortController();
      read = controller;
      try {
        const value = await tutorApi.get(id, controller.signal);
        if (!controller.signal.aborted && !busy.current && value.is_current && value.type_match?.selected_type) {
          setSnapshot(old => old?.id === value.id && old.revision === value.revision &&
            old.input_version_number === value.input_version_number ? {...old, type_match: value.type_match} : old);
        }
      } catch { /* The next manual refresh can recover a transient read failure. */ }
      finally { read = undefined; }
    };
    window.addEventListener('focus', refresh);
    return () => { read?.abort(); window.removeEventListener('focus', refresh); };
  }, [id, reviewStatus]);
  const lease = snapshot?.pending_request?.status === "running" ? snapshot.pending_request.lease_expires_at : undefined;
  useEffect(() => {
    // Only the expiry transition changes the UI. Avoid rerendering the notebook every 200 ms.
    if (!lease || lease * 1000 <= clock) return;
    const timer = window.setTimeout(() => setClock(Date.now()), Math.max(0, lease * 1000 - Date.now()));
    return () => window.clearTimeout(timer);
  }, [lease, clock]);
  useEffect(() => {
    if (id === null || pending || snapshot?.pending_request?.status !== "running") return;
    // 복원 중에는 저장 상태만 읽으며 새 모델 요청을 만들지 않는다.
    const interval = window.setInterval(() => { if (!busy.current) void load(true); }, 3000);
    return () => window.clearInterval(interval);
  }, [id, pending, snapshot?.pending_request?.status]);

  async function begin(event: FormEvent) {
    event.preventDefault();
    if (busy.current || sourceLoading || selectedSource && !source || !showTargetForm || !confirmed || !startTarget) return;
    busy.current = true; setPending("문제를 확인하고 튜터를 준비하고 있어요…"); setError("");
    try {
      const signal = controller.current?.signal;
      let current = source;
      if (!current) {
        current = await solutionApi.create(question.trim(), signal);
        if (alive.current) setSource(current);
      }
      if (!current.latest_input) throw new ApiError(409, null);
      if (!current.latest_input.confirmed_at) {
        if (current.input_kind === "photo") throw new ApiError(409, "사진을 먼저 확인해 주세요.");
        current = await solutionApi.confirmProblem(current.id, current.latest_input.content_text, current.latest_input.version_number, signal);
        if (alive.current) setSource(current);
      }
      if (!targetPreview) {
        if (alive.current) {
          setSelectedSource(String(current.id));
          setQuestions((items) => items.some((item) => item.id === current!.id) ? items : [current!, ...items]);
        }
        const preview = await tutorApi.targets(current.id, signal);
        if (preview.submission_id !== current.id || preview.input_version_number !== current.latest_input!.version_number) throw new ApiError(409, null);
        if (!alive.current) return;
        setTargetPreview(preview);
        if (preview.status === "selection_required" && !target.trim()) {
          setTarget(""); setConfirmed(false); setManualType(null); setNotice("문제 원문을 저장했어요. 이번에 풀 소문항을 선택하고 내용을 확인한 뒤 시작해 주세요.");
          return;
        }
        if (!target.trim()) setTarget(preview.normalized_text ?? startTarget);
      }
      const value = await tutorApi.start(current.id, current.latest_input!.version_number, startTarget, signal, {type: manualType, choiceId});
      if (alive.current) { store(`${storagePrefix}:entry`, null); store(`didgo:tutor:${userId}:new:photo`, null); location.hash = studyTutorHref(value.id,origin); }
    } catch (reason) { fail(reason); }
    finally { busy.current = false; if (alive.current) setPending(""); }
  }
  async function chooseSource(value: string) {
    const request = ++sourceRequest.current;
    setSelectedSource(value); setSource(null); setTargetPreview(null); setTarget(""); setError(""); setConfirmed(false);
    setChoiceId(null); setManualType(null);
    setChoosingNewTarget(false);
    setSourceLoading(!!value);
    if (!value) return;
    try {
      const { submission: current, preview } = await readSource(Number(value), controller.current?.signal);
      if (alive.current && sourceRequest.current === request) {
        setSource(current); setTargetPreview(preview); setMode(current.input_kind === "photo" ? "photo" : "text"); setReviewingInput(true);
        setTarget(preview?.normalized_text ?? "");
      }
    } catch (reason) { if (sourceRequest.current === request) fail(reason); }
    finally { if (alive.current && sourceRequest.current === request) setSourceLoading(false); }
  }
  async function restartWithTarget(choice: TutorTargetChoice) {
    if (busy.current || !snapshot?.is_current) return;
    busy.current = true; setPending("선택한 소문항으로 새 튜터를 준비하고 있어요…"); setError("");
    try {
      const value = await tutorApi.start(snapshot.submission_id, snapshot.input_version_number, choice.target_text,
        controller.current?.signal, {choiceId: choice.id});
      if (alive.current) location.hash = studyTutorHref(value.id,origin);
    } catch (reason) { fail(reason); }
    finally { busy.current = false; if (alive.current) setPending(""); }
  }
  async function send(intent: TutorIntent, saved?: Pending, notebookWork?: {steps: Step[]; notebook?: NotebookPage[]; notebook_reset?: boolean}, questionText = studentText, trace = startTiming(intent)): Promise<boolean> {
    if (busy.current || !snapshot || !canSubmit || readingPhoto || photoSteps) return false;
    if (!saved && retry) { setError("이전 요청의 저장 상태를 먼저 확인하거나 같은 요청을 다시 시도해 주세요."); return false; }
    let request: Pending;
    try {
      const binding = notebookWork?.notebook_reset ? {notebook_reset: true} : notebookWork?.notebook ? {notebook: notebookWork.notebook}
        : snapshot.state.last_notebook?.request_id ? {notebook_ref: snapshot.state.last_notebook.request_id} : {};
      const activeSteps = notebookWork?.steps ?? (inputMode === "keyboard" && !snapshot.state.last_notebook
        ? steps.filter(step => !step.id.startsWith("ink-image-")) : steps);
      request = saved ? { ...saved, startedAt: Date.now() } : { body: {
        ...prepareWebTurn(snapshot, activeSteps, inputMode === "handwriting" ? "" : entry, questionText, intent, crypto.randomUUID(), crypto.randomUUID(), drawingStep?.id),
        ...binding,
        work_input_mode: inputMode === 'handwriting' && correctedNotebookText.current && !notebookWork ? 'keyboard' : inputMode,
      }, startedAt: Date.now() };
    } catch (reason) { setError(reason instanceof Error ? reason.message : "풀이를 확인해 주세요."); return false; }
    if (!saved && (intent === "submit" || notebookWork)) { setSteps(request.body.steps); setEntry(""); }
    const label = request.body.intent === "submit" && independentAttempt ? "풀이 확인" : intentLabel[request.body.intent];
    cancelSessionRead();
    busy.current = true; setPending(`${label}을 준비하고 있어요…`); setError(""); setNotice("");
    setClock(Date.now()); setRetry(request); store(`${storagePrefix}:pending`, request);
    const started = performance.now();
    if (inputMode === 'handwriting' && request.body.intent === 'submit')
      collapseAfterReview.current = {sessionId:snapshot.id,requestId:request.body.request_id};
    trace.step("prepare");
    sent.current = { requestId: request.body.request_id, timing: trace };
    try {
      const value = await tutorApi.turn(snapshot.id, request.body, controller.current?.signal);
      if (!alive.current) return false;
      const folding = collapseAfterReview.current?.sessionId === value.id
        && collapseAfterReview.current.requestId === request.body.request_id;
      apply(value, true);
      if (value.events.some((event) => event.request_id === request.body.request_id)) {
        if (request.body.notebook || request.body.notebook_reset || request.body.notebook_ref && !padDirty)
          padRef.current?.markReviewed(value.state.last_notebook?.request_id);
        setArrival((performance.now() - started) / 1000);
        setNotice("응답과 학습 상태를 저장했어요.");
        if (!folding) window.requestAnimationFrame(() => responseAnchor.current?.scrollIntoView({ behavior: "smooth", block: "center" }));
      } else setNotice("같은 요청이 처리 중이에요. 저장된 결과를 확인하고 있어요.");
      return true;
    } catch (reason) {
      if (alive.current && inputMode === 'handwriting' && request.body.intent === 'submit') setPadCollapsed(false);
      fail(reason); if (alive.current) void load(true); return false;
    }
    finally { busy.current = false; if (alive.current) setPending(""); }
  }
  async function sendCurrent(intent: TutorIntent, questionText = studentText): Promise<boolean> {
    if (busy.current || readingPhoto || photoSteps) return false;
    if (inputMode === "handwriting" && padDirty) {
      if (!padRef.current?.hasInk()) {
        if (intent !== "submit" || questionText.trim()) return send(intent, undefined, {steps:[],notebook_reset:true}, questionText);
        else setError("필기판에 풀이를 적어 주세요. 막혔다면 도움받기를 눌러 주세요.");
        return false;
      }
      const trace = startTiming(intent);
      const reading = await padRef.current.read();
      if (!reading) setPadCollapsed(false);
      trace.step("handwriting");
      return reading ? send(intent, undefined, reading, questionText, trace) : false;
    } else return send(intent, undefined, undefined, questionText);
  }
  async function endTutoring() {
    if (busy.current || !snapshot || !snapshot.is_current || snapshot.state.session_end || readingPhoto || voiceBusy) return;
    cancelSessionRead();
    busy.current = true; setPending("풀이를 저장하고 튜터링을 종료하고 있어요…"); setError("");
    try {
      const captured = padDirty ? await padRef.current?.capture() : undefined;
      const draft = [...(photoSteps ?? steps)].filter(step => step.text.trim() || step.state === "uncertain");
      if (entry.trim()) draft.push({ id: crypto.randomUUID(), text: entry.trim(), state: "active" });
      const body = { request_id: crypto.randomUUID(), expected_revision: snapshot.revision,
        student_text: studentText, steps: draft, work_input_mode: inputMode,
        ...(captured?.length ? { notebook: captured } : padDirty ? { notebook_reset: true }
          : snapshot.state.last_notebook ? { notebook_ref: snapshot.state.last_notebook.request_id } : {}) };
      const value = await tutorApi.end(snapshot.id, body, controller.current?.signal);
      if (!alive.current) return;
      apply(value, false); setNotice("튜터링을 종료했어요. 작성한 풀이와 받은 도움을 저장했어요.");
      window.requestAnimationFrame(() => document.querySelector(".q-next-learning")?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (reason) { fail(reason); if (alive.current) void load(true); }
    finally { busy.current = false; if (alive.current) setPending(""); }
  }
  function updateStep(id: string, changes: Partial<Step>) {
    const update = (current: Step[]) => current.map((step) => step.id === id ? { ...step, ...changes } : step);
    if (photoSteps) setPhotoSteps(update(photoSteps));
    else setSteps(update);
  }
  const disabled = loading || pending !== "" || mode === "photo" && inputPhotoBusy;
  const running = snapshot?.pending_request?.status === "running" &&
    (snapshot.pending_request.lease_expires_at === undefined || snapshot.pending_request.lease_expires_at * 1000 > clock);
  const sourceUnconfirmed = source?.input_kind === "photo" && !source.latest_input?.confirmed_at;
  const wholeProblem = !!targetPreview?.work_instruction ||
    ["word_problem", "blank_equation", "corrected_calculation", "expression_recovery", "linear_equation_transform", "linear_inequality"].includes(targetPreview?.status ?? "");
  const wholeTarget = targetPreview && ["substitution", "rational_order"].includes(targetPreview.status)
    ? targetPreview.normalized_text : wholeProblem ? source?.latest_input?.content_text : undefined;
  const savedForSource = sourceUnconfirmed ? [] : targetPreview?.saved_sessions ?? [];
  const hasWholeTargetSession = !!wholeTarget && savedForSource.some((item) => item.target_text === wholeTarget.trim());
  const showTargetForm = !savedForSource.length || choosingNewTarget;
  const confirmedPhotoText = source?.input_kind === "photo" && source.latest_input?.confirmed_at
    && targetPreview?.status === "open_problem" ? source.latest_input.content_text : "";
  const independentAttempt = snapshot?.attempt_mode === "independent" || snapshot?.attempt_mode === "review";
  const solvedWithHelp = snapshot?.state.learning_status !== "solved_without_recorded_help" &&
    (snapshot?.state.assisted || snapshot?.state.answer_revealed);
  const requiresTarget = snapshot?.target_selection?.status === "selection_required";
  const canSubmit = snapshot?.is_current === true && snapshot.can_submit !== false && !requiresTarget;
  const baseEditingDisabled = disabled || !canSubmit || !!retry || !!running || readingPhoto;
  const editingDisabled = baseEditingDisabled || voiceBusy;
  const submittingDisabled = editingDisabled || photoSteps !== null;
  const startTarget = wholeTarget ?? (source ? target.trim() : target.trim() || question.trim());
  const wordProblem = snapshot?.target_selection?.status === "word_problem";
  const blankProblem = snapshot?.target_selection?.status === "blank_equation";
  const correctedCalculation = snapshot?.target_selection?.status === "corrected_calculation";
  const consecutiveProblem = snapshot?.target_selection?.word_type_code === "7103064";
  const drawing = snapshot?.target_selection?.drawing;
  const drawingStep = drawing ? [...steps].reverse().find((step) => step.state === "active" && isDrawingStep(step.text)) : undefined;
  const workSteps = steps.filter((step) => step.id !== drawingStep?.id);
  function changeDrawing(text: string) {
    const fallbackId = drawingStep?.id ?? crypto.randomUUID();
    setSteps((current) => {
      const isActiveDrawing = (step: Step) => step.state === "active" && isDrawingStep(step.text);
      const id = current.find(isActiveDrawing)?.id ?? fallbackId;
      const work = current.filter((step) => !isActiveDrawing(step));
      return text ? [...work, { id, text, state: "active" }] : work;
    });
  }
  const last = snapshot?.events?.at(-1);
  const writtenSteps = writtenWork(steps);
  const lastSubmission = [...(snapshot?.events ?? [])].reverse().find((event) => event.intent === "submit");
  const currentSubmission = !photoSteps && lastSubmission && sameWork(lastSubmission.steps, writtenSteps)
    && lastSubmission.student_text.trim() === studentText.trim() ? lastSubmission : null;
  const currentCheck = currentSubmission?.response.verification ?? null;
  const drawingWrong = !!drawingStep && !independentAttempt && currentCheck?.first_error_step_id === drawingStep.id;
  const drawingUnresolved = !!drawingStep && currentCheck?.earliest_unresolved_step_id === drawingStep.id;
  const drawingFeedback = drawingWrong
    ? currentCheck?.steps?.find((step) => step.step_id === drawingStep?.id)?.reason
    : drawingUnresolved ? lastSubmission?.response.message : undefined;
  const drawingProps = { text: drawingStep?.text ?? "", onChange: changeDrawing,
    disabled: submittingDisabled, feedback: drawingFeedback, wrong: drawingWrong };

  function adoptPhoto(replace: boolean) {
    if (!photoSteps) return;
    const next = replace ? [...photoSteps, ...(drawingStep ? [drawingStep] : [])] : [...writtenSteps, ...photoSteps];
    if (next.length > 100 || next.reduce((n,s) => n+s.text.length,0) > 24000) { setPhotoError("풀이를 100줄, 24,000자 이내로 정리해 주세요."); return; }
    setSteps(next); setPhotoSteps(null); setPhotoError(""); setPhotoOpen(false);
    setNotice(next.some(s => s.state === "uncertain") ? "사진과 대조하고 확인이 필요한 줄을 수정해 주세요." : "사진 풀이를 입력했어요. 풀이 확인을 눌러 주세요.");
  }
  const response = snapshot ? matchingResponse(snapshot, steps, studentText) : null;
  const hint = guidanceKind(response) === 'hint' ? response : null;
  const guidanceNotice = guidanceKind(response) === 'notice' ? response : null;
  const hintIntent = nextHintIntent(response);
  const answer = savedWebAnswer(snapshot);
  const verified = !(inputMode === "handwriting" && padDirty) && !!snapshot && verifiedWebWork(snapshot, steps, entry, studentText);
  const reviewedComplete = !(inputMode === "handwriting" && padDirty) && !!snapshot && reviewedWebCompletion(snapshot, steps, entry, studentText);
  const manuallyEnded = snapshot?.state.session_end?.reason === "student";
  const tutoringFinished = manuallyEnded || verified || reviewedComplete;
  const activePadDirty = inputMode === "handwriting" && padDirty;
  const alternative = !!snapshot?.alternative_practice && !activePadDirty && !entry.trim() && currentSubmission === last && !!last;
  const colorReview = snapshot?.is_current && !independentAttempt && !activePadDirty && !pending && !running &&
    (inputMode === "handwriting" || !entry.trim()) ? currentCheck : null;
  const colorAiReview = currentAiReview(colorReview, currentSubmission?.response);
  const aiReview = colorAiReview;
  const stepFeedback = tutorStepFeedback(writtenSteps, colorReview, currentSubmission?.response);
  const currentFirstError = colorAiReview ? colorAiReview.current_first_error_step_id ?? null : colorReview?.first_error_step_id;
  const visibleSteps = workSteps.map((step,index) => ({step,index})).filter(({step}) => !step.id.startsWith('ink-image-') && step.state !== "deleted" && (step.text.trim() || step.state === "uncertain"));
  const answerControl = <button type="button" className="q-answer" disabled={!answer && submittingDisabled} onClick={() => {
    if (answerOpen) { setAnswerOpen(false); return; }
    setAnswerOpen(true); if (!answer) void send("answer");
  }}>{answerOpen ? "풀이 입력으로" : "정답 보기"}</button>;
  return <div className="question-flow solution-workspace tutor-workspace" aria-busy={disabled}>
    {snapshot?.review_goal && <aside className="q-notice" aria-label="이번 복습 목표"><strong>{snapshot.review_goal.round}차 복습 · {snapshot.review_goal.title}</strong><p>{snapshot.review_goal.description}</p></aside>}
    <div className="q-heading"><div className="q-return-links"><a href={studyListHref(origin)}>{origin === "today" ? "← 오늘 할 학습으로" : origin === "continue" ? "← 이어서 풀기 목록으로" : origin === "learning" ? "← 내 학습으로" : "← 홈으로"}</a>{id && <a href="#tutor/new">새 문제 질문하기</a>}</div>
      <p className="q-eyebrow">{snapshot ? origin === "today" ? "오늘의 복습 · 새 문제" : `${teacherName} 선생님 · ${tutoringFinished ? "튜터링 완료" : "학습 중"}` : "문제 등록"}</p>
      <h2>{snapshot ? tutoringFinished ? "이번 문제를 마쳤어요" : origin === "today" ? "배운 내용을 복습해봅시다" : snapshot.attempt_mode === "review" ? "배운 내용을 다시 풀어봐요" : snapshot.attempt_mode === "independent" ? "이번에는 혼자 풀어봐요" : "한 단계씩 풀어봐요" : reviewingInput ? "문제 내용 확인" : "어떤 문제를 풀어볼까요?"}</h2>
    </div>
    {error && <div className="q-error" role="alert"><p>{error}</p><button type="button" className="q-button" disabled={disabled} onClick={() => void (id === null && selectedSource ? chooseSource(selectedSource) : load(true))}>저장 상태 다시 확인</button></div>}
    {notice && <p className="q-notice" role="status">{notice}</p>}
    {loading && <p className="q-notice" role="status">저장된 내용을 불러오고 있어요…</p>}
    {pending && <p className="q-notice" role="status">{pending}</p>}

    {!loading && id === null && <>
      <div className="q-mode-tabs" role="tablist" aria-label="문제 입력 방법">{(["photo","text"] as const).map(value => <button key={value} id={`question-tab-${value}`} type="button" role="tab" aria-selected={mode === value} aria-controls={`question-panel-${value}`} disabled={disabled} onClick={() => {
        if (mode === value && !reviewingInput) return;
        setMode(value); setReviewingInput(false); void chooseSource("");
      }}>{value === "photo" ? "사진" : "수식 입력"}</button>)}</div>
      <div id="question-panel-photo" role="tabpanel" aria-labelledby="question-tab-photo" hidden={mode !== "photo"}>
        <ProblemReviewPage embedded restoreSaved={!freshStart} initialSubmissionId={numericId(selectedSource)} storageKey={`didgo:tutor:${userId}:new:photo`} onBusyChange={setInputPhotoBusy}
          tutorType={manualType} tutorOptions={<TutorTypePicker value={manualType} onChange={setManualType} disabled={disabled || sourceLoading} />} onTutor={session => {
          store(`${storagePrefix}:entry`, null); store(`didgo:tutor:${userId}:new:photo`, null);
          location.hash = studyTutorHref(session.id, origin);
        }}/>
      </div>
      <div id="question-panel-text" role="tabpanel" aria-labelledby="question-tab-text" hidden={mode !== "text" || reviewingInput} className="q-card q-entry-card">
        <h3>문제를 수식으로 입력하세요</h3><label className="q-label" htmlFor="question-entry">문제 내용</label>
        <textarea id="question-entry" className="q-input q-question-input" value={question} maxLength={10000} rows={5} disabled={disabled} placeholder="예: 2x + 3 = 11의 해를 구하세요." onChange={event => { setQuestion(event.target.value); setTarget(""); setConfirmed(false); }}/>
        <button type="button" className="q-text-button" disabled={disabled} onClick={() => setMathOpen(true)}>수식 키보드 열기</button>
        <button type="button" className="q-button is-yellow" disabled={disabled || !question.trim()} onClick={() => { setConfirmed(false); setReviewingInput(true); }}>문제 내용 확인</button>
      </div>
      <QuestionDialog open={mathOpen} title="수식 입력" close={() => setMathOpen(false)}>{mathOpen && <MathPad initialLatex="" onApply={latex => {setQuestion(value => value + (value.trim() ? " " : "") + latex);setConfirmed(false);setMathOpen(false);}} onCancel={() => setMathOpen(false)}/>}</QuestionDialog>
      {reviewingInput && mode === "text" && <section className="q-card q-confirm-card"><span className="q-card-number">01</span><h3>문제 내용 확인</h3>
        <p className="q-caption">문제가 맞는지 확인하고, 여러 소문항이 있으면 이번에 풀 부분을 선택해 주세요.</p>
        <form className="solution-form" onSubmit={begin}>
                      {source ? <>
              <p className="solution-help">저장된 원문</p><TutorText text={source.latest_input?.content_text ?? "사진 인식 내용을 먼저 확인해 주세요."} />
              {source.input_kind === "photo" && <a className="solution-inline-link" href={`/review?submission=${source.id}`}>사진·인식 내용 확인하기 →</a>}
              <TypeReference match={source.type_match} />
            </> : selectedSource ? <p className="solution-help" role="status">{sourceLoading ? "선택한 문제를 불러오고 있어요…" : "문제를 불러오지 못했어요. 저장한 문제를 다시 선택해 주세요."}</p> : <label className="solution-label" htmlFor="tutor-question">문제의 본문·식
              <textarea id="tutor-question" className="solution-input" rows={4} value={question} maxLength={10000} required disabled={disabled}
                placeholder="예시 (4x+5)+(2x-6)을 간단히 하세요." onChange={(event) => { setQuestion(event.target.value); setConfirmed(false); setManualType(null); }} /></label>}
            {savedForSource.length > 0 && <section className="tutor-target-preview" aria-labelledby="tutor-saved-source-title">
              <h3 id="tutor-saved-source-title">이 사진으로 풀던 기록</h3>
              <ul className="solution-list">{savedForSource.map((item) => <li key={item.id}>
                <a className="solution-list-item" href={`#tutor/${item.id}`}>
                  <span>{item.target_choice_id ? `(${item.target_choice_id.replace("subquestion-", "")}) 이어서 풀기` : "이어서 풀기"}</span><TutorText text={item.target_text} />
                </a>
              </li>)}</ul>
              {!hasWholeTargetSession && <button type="button" className="solution-button is-secondary" aria-expanded={choosingNewTarget}
                onClick={() => setChoosingNewTarget(!choosingNewTarget)}>
                {choosingNewTarget ? "새 풀이 입력 닫기" : wholeTarget ? "이 문제로 새 풀이 시작" : "이 사진에서 다른 부분 풀기"}
              </button>}
            </section>}
            {showTargetForm && <>
              {targetPreview && <div className={`tutor-target-preview ${targetPreview.status === "selection_required" ? "is-selection-required" : ""}`}>
                <p><strong>{targetPreview.status === "selection_required" ? "이번에 풀 소문항을 선택해 주세요" : "이번에 풀 대상 확인"}</strong></p>
                <p className="solution-help">{targetPreview.message}</p>
                <TargetChoices choices={targetPreview.choices} selectedId={choiceId} disabled={disabled || sourceLoading}
                  onSelect={(choice) => { setTarget(choice.target_text); setChoiceId(choice.id); setManualType(null); setConfirmed(false); }} />
                {confirmedPhotoText && <button type="button" className="solution-button is-secondary" disabled={disabled || sourceLoading}
                  onClick={() => { setTarget(confirmedPhotoText); setConfirmed(true); }}>
                  확인한 문제 전체 사용
                </button>}
              </div>}
              {!wholeTarget && <><label className="solution-label" htmlFor="tutor-target">이번에 풀 부분 또는 식
                <textarea id="tutor-target" className="solution-input" rows={3} value={target} maxLength={24000} disabled={disabled || sourceLoading || !!selectedSource && !source}
                  placeholder={source?.input_kind === "photo" ? "위에서 소문항을 선택하거나, 이번에 풀 한 문제·식을 직접 적어 주세요." : "한 문제 전체 또는 선택한 소문항·식을 적어 주세요."}
                  onChange={(event) => { setTarget(event.target.value); setChoiceId(null); setManualType(null); setConfirmed(false); }} /></label>
              <p className="solution-help">문장제는 문제 전체를 입력해 주세요. 사진에 여러 문제가 있으면 이번에 풀 소문항을 골라 주세요.</p>
              {!selectedSource && !question.trim() && !target.trim() && <button type="button" className="solution-button is-secondary"
                disabled={disabled || sourceLoading} onClick={() => {
                  setQuestion("통계 탐구: 주변 물건 두 종류의 측정값 비교");
                  setChoiceId(null); setManualType(null); setConfirmed(false);
                }}>직접 모은 자료로 통계 탐구</button>}</>}
              {startTarget && <TutorTypePicker key={`${source?.id ?? "text"}:${choiceId ?? "whole"}`} value={manualType}
                onChange={setManualType} disabled={disabled || sourceLoading || sourceUnconfirmed} />}
              <label className="tutor-confirm"><input type="checkbox" checked={confirmed} disabled={disabled || sourceLoading || !!selectedSource && !source || sourceUnconfirmed || !startTarget}
                onChange={(event) => setConfirmed(event.target.checked)} />문제 내용과 이번에 풀 대상을 확인했어요.</label>
              {sourceUnconfirmed && <p className="solution-notice is-warning">사진 확인 화면에서 인식한 문제를 먼저 확인해 주세요.</p>}
              <button className="solution-button" disabled={disabled || sourceLoading || !!selectedSource && !source || !confirmed || sourceUnconfirmed || !startTarget}>이 문제로 풀기</button>
            </>}

        </form>
        <button className="q-text-button" type="button" disabled={disabled} onClick={() => { setReviewingInput(false); if (mode === "text") { setQuestion(source?.latest_input?.content_text ?? question); void chooseSource(""); } }}>← 입력으로 돌아가기</button>
      </section>}
      <details className="q-card q-saved"><summary>풀던 문제 이어서 풀기</summary>
        {recordsLoading && <p className="q-caption" role="status">저장된 기록을 불러오고 있어요…</p>}
        {recordsError && <div role="alert"><p className="q-caption">{recordsError}</p><button type="button" className="q-text-button" disabled={recordsLoading} onClick={() => void loadRecords()}>기록 다시 불러오기</button></div>}
        <label className="q-label">저장한 문제 선택<select className="q-input" value={selectedSource} disabled={disabled || recordsLoading} onChange={event => void chooseSource(event.target.value)}><option value="">문제를 선택하세요</option>{questions.map(item => <option value={item.id} key={item.id}>{readableTextPreview(item.latest_input?.content_text ?? item.original_filename ?? "사진 인식 대기",55)}</option>)}</select></label>
        {limitedRecords && <p className="q-caption">서버가 제공하는 최근 100개 기록을 표시해요.</p>}<ul className="q-saved-list">{sessions.map(item => <li key={item.id}><a href={`#tutor/${item.id}`}><TutorText text={item.target_text} inline /><small>{item.state.solved ? "풀이 확인" : "학습 중"} · {timeLabel(item.created_at)}</small></a></li>)}</ul>
        {!recordsLoading && !recordsError && !sessions.length && <p className="q-caption">아직 저장된 풀이가 없어요.</p>}
        <a className="q-text-button" href="#history/solutions">기존 사진·수식 풀이 기록 보기 →</a>
      </details>
    </>}

    {!loading && snapshot && <>
            {!snapshot.is_current && <div className="solution-notice is-warning">문제 내용이 바뀌어 이 기록은 이전 버전이에요. <a href={`#tutor/from-submission/${snapshot.submission_id}`}>현재 문제로 다시 시작하기</a></div>}
      {requiresTarget && <section className="solution-notice is-warning tutor-target-recovery" aria-labelledby="tutor-target-recovery-title">
        <h2 id="tutor-target-recovery-title">풀 문제를 먼저 확인해 주세요</h2>
        <p>여러 문제가 함께 있는 이전 기록이에요. 입력 화면에서 풀 문제를 선택해 주세요. 작성한 풀이와 도움 기록은 보관돼요.</p>
        <a className="solution-inline-link" href={`#tutor/from-submission/${snapshot.submission_id}`}>
          {snapshot.input_kind === 'photo' ? 'OCR 화면에서 문제 선택하기 →' : '입력 화면에서 문제 선택하기 →'}</a>
      </section>}
      {snapshot.is_current && !canSubmit && !requiresTarget && !snapshot.state.solved && !manuallyEnded && <p className="solution-notice">이 학습 시도는 더 이상 제출할 수 없어요. 저장된 풀이를 확인하고 다음 학습 경로에서 이어가 주세요.</p>}

      <div className="q-solve-grid"><section className="q-card q-problem-card"><span className="q-card-number">01</span><h3>문제</h3><div className="q-math-box"><TutorText text={snapshot.target_text}/></div>
        {snapshot.geometry_image && <>
          {snapshot.geometry_image.subquestion !== null && <p className="q-caption">원본 그림에서 ({snapshot.geometry_image.subquestion})번을 풀어요.</p>}
          <img className="tutor-source-photo" src={`/api/tutor-sessions/${snapshot.id}/geometry-image`} alt="이번에 풀 문제의 원본 그림" />
        </>}
        {snapshot.problem_visuals?.map(visual => <figure key={visual.id}>
          <img className="tutor-source-photo" src={`/api/tutor-sessions/${snapshot.id}/visuals/${encodeURIComponent(visual.id)}`} alt="문제의 도형과 그림 선택지를 함께 담은 이미지" />
          <figcaption className="q-caption">문제 그림</figcaption>
        </figure>)}
        {snapshot.input_kind === "photo" && !snapshot.problem_visuals?.length && <img className="tutor-source-photo" src={`/api/submissions/${snapshot.submission_id}/photo`} alt="업로드한 원본 문제 사진" />}
        <details className="q-origin"><summary>원본 문제와 입력 내용 확인 →</summary><TutorText text={snapshot.source_text}/>
          {snapshot.input_kind === "photo" && <a href={`/review?submission=${snapshot.submission_id}`}>문제 내용 수정하기 →</a>}
          {snapshot.condition_extraction && <ProblemConditions extraction={snapshot.condition_extraction}
            hideTables={reviewTextDisplayParts(snapshot.source_text).some(part => part.kind === "table")}/>}
          {!independentAttempt && <TypeReference match={snapshot.type_match}/>}
        </details>
      </section><div className="q-work-column">
        <section className="q-card q-work-card"><span className="q-card-number">02</span><div className="q-card-heading"><h3>{answerOpen ? "정답과 풀이" : manuallyEnded ? "저장한 풀이" : tutoringFinished ? "풀이 확인 완료" : "내 풀이"}</h3><div className="q-session-actions">{!tutoringFinished && snapshot.is_current && <button type="button" className="q-text-button" disabled={disabled || readingPhoto || voiceBusy} onClick={() => void endTutoring()}>튜터링 종료</button>}{answerControl}</div></div>
          {!answerOpen && !manuallyEnded && <div className="q-notebook-modes" role="group" aria-label="풀이 입력 방법">
            <button type="button" className="q-text-button" aria-pressed={inputMode === "handwriting"} disabled={editingDisabled}
              onClick={() => {setInputMode("handwriting");setPadCollapsed(false);}}>손글씨</button>
            <button type="button" className="q-text-button" aria-pressed={inputMode === "keyboard"} disabled={editingDisabled}
              onClick={() => setInputMode("keyboard")}>직접 입력</button>
            <button type="button" className="q-text-button" disabled={editingDisabled}
              onClick={() => {setInputMode("keyboard");setPhotoError("");setPhotoOpen(true);}}>사진 올리기</button>
          </div>}
          {inputMode === "keyboard" && padDirty && <p className="q-caption">필기판에 제출하지 않은 내용이 있어요. 지금은 키보드 입력을 확인하며, 필기는 그대로 보관해요.</p>}
          <div hidden={answerOpen || (manuallyEnded ? !snapshot.state.last_notebook : inputMode !== "handwriting")} inert={voiceBusy}>
          <div className="q-notebook-toggle">
            <button type="button" className="q-text-button" aria-expanded={!padCollapsed}
              aria-controls={`notebook-${snapshot.id}`} disabled={disabled || readingPhoto || voiceBusy || !!running}
              onClick={() => setPadCollapsed(value => !value)}>{padCollapsed ? '필기 다시 열기' : '필기 접기'}</button>
          </div>
          <div id={`notebook-${snapshot.id}`}>
          <TutorHandwritingPad
            ref={padRef}
            key={`handwriting-${snapshot.id}-${snapshot.state.session_end?.request_id ?? "active"}`}
            expanded
            collapsed={padCollapsed}
            storageKey={`${storagePrefix}:notebook`}
            initialNotebook={snapshot.state.last_notebook ?? (retry?.body.notebook ? {
              request_id: retry.body.request_id, pages: retry.body.notebook.map(page => ({...page,image_url:page.data_url})),
            } : undefined)}
            previousSteps={steps}
            onDirtyChange={dirty => { if (dirty) correctedNotebookText.current = false; setPadDirty(dirty); }}
            sessionId={snapshot.id}
            revision={snapshot.revision}
            loginUrl={loginUrl}
            disabled={baseEditingDisabled}
            reviewing={photoSteps !== null}
            checking={!!pending || !!running}
            onReading={setReadingPhoto}
          />
          </div>
          </div>
          <div ref={feedbackAnchor} className="q-feedback-anchor" />
          {manuallyEnded && !answerOpen && <div className="q-saved-work" aria-label="종료할 때 저장한 풀이">
            {visibleSteps.map(({step}) => <TutorText key={step.id} text={step.text} />)}
            {studentText && <TutorText text={studentText} />}
            {!snapshot.state.last_notebook && !visibleSteps.length && !studentText && <p className="q-caption">작성한 풀이 없이 튜터링을 종료했어요.</p>}
          </div>}
          {answerOpen ? <div ref={responseAnchor} className="q-answer-body" aria-live="polite">{answer ? <><div className="q-math-box"><TutorText text={answer.response.message} generated/></div><p className="q-caption">정답을 확인한 기록은 도움 없이 푼 기록과 구분해요.</p></> : last?.intent === "answer" ? <TutorText text={last.response.message} generated/> : <p className="q-caption">{pending || running ? "정답과 풀이를 준비하고 있어요…" : "정답 요청 결과를 확인하지 못했어요. 아래에서 저장 상태를 확인해 주세요."}</p>}</div> : manuallyEnded ? null : <>
            {!!colorAiReview?.item_reviews?.length && <section className="tutor-item-review" aria-label="물음별 풀이 검토" aria-live="polite">
              <h4>물음별 확인</h4>
              <ul>{colorAiReview.item_reviews.map(item => <li key={item.item_id}>
                <span>{item.label}</span><span>{item.judgement === 'correct' ? item.complete ? '맞음' : '답은 맞음 · 풀이 확인 필요'
                  : item.judgement === 'incorrect' ? '수정 필요' : item.judgement === 'not_answered' ? '아직 답하지 않음' : '판단 보류'}</span>
              </li>)}</ul>
            </section>}
            {inputMode === "handwriting" && (colorReview || colorAiReview) && visibleSteps.length > 0 && <section className="tutor-step-review" aria-label="줄별 풀이 검토" aria-live="polite">
              <ol className="tutor-reviewed-lines">{visibleSteps.map(({ step, index }) => {
                const feedback = stepFeedback.get(step.id);
                return <li key={step.id} className={`tutor-reviewed-line is-${feedback?.tone ?? "unreviewed"}`}>
                  <span className="tutor-review-number">{index + 1}번 줄</span>
                  <div className="tutor-review-expression"><TutorText text={step.text} /></div>
                  <strong className="tutor-review-label">{feedback?.label ?? "검토 전"}</strong>
                </li>;
              })}</ol>
              {currentFirstError && <p className="q-caption">뒤쪽 줄은 앞의 오류 영향을 받을 수 있어요. 빨간 줄부터 수정하고 다시 확인해 주세요.</p>}
            </section>}
            {inputMode === "handwriting" && activePadDirty && lastSubmission && <p className="q-caption" role="status">필기를 수정했어요. ‘풀이 확인’을 누르면 바뀐 풀이에 맞춰 색 표시를 갱신해요.</p>}
            <div hidden={inputMode !== "keyboard"}><ol className="q-work-lines">{visibleSteps.map(({step,index}) => {
              const checked = currentCheck?.steps?.find(value => value.step_id === step.id);
              const wrong = !independentAttempt && currentCheck?.first_error_step_id === step.id;
              const uncertain = step.state === "uncertain" || currentCheck?.earliest_unresolved_step_id === step.id || checked?.reason_code === "word_setup_unreadable";
              const supportsFinalAnswer = snapshot.target_selection?.supports_final_answer && step.state === "active";
              const finalAnswer = supportsFinalAnswer && finalAnswerPrefix.test(step.text);
              const lineMessage = step.state === "uncertain" ? undefined : uncertain ? lastSubmission?.response.message : wrong ? checked?.reason : undefined;
              const lineMessageId = lineMessage ? `tutor-line-result-${step.id}` : undefined;
              const feedback = stepFeedback.get(step.id);
              return <li className={`q-work-line${wrong ? " is-wrong" : ""}${uncertain ? " is-uncertain" : ""}${colorReview ? ` has-step-review is-step-${feedback?.tone ?? "unreviewed"}` : ""}`} key={step.id}>
                <span className="q-line-number">{index+1}</span><label className="q-line-field"><span className="q-sr-only">풀이 {index+1}번째 줄</span><input className="q-input" value={step.text} maxLength={maxStepLength} disabled={editingDisabled || !!photoSteps} aria-invalid={wrong || undefined} aria-describedby={lineMessageId} onChange={event => updateStep(step.id,{text:event.target.value})}/></label>
                <button type="button" className="q-minus" aria-label={`풀이 ${index+1}번째 줄 지우기`} disabled={editingDisabled || !!photoSteps} onClick={() => updateStep(step.id,{state:"deleted"})}><StudentIcon name="minus"/></button>
                {uncertain && <label className="q-line-note">사진과 대조한 줄 상태<select value={step.state} disabled={editingDisabled || !!photoSteps} onChange={event => updateStep(step.id,{state:event.target.value as Step["state"]})}><option value="uncertain">확인 필요</option><option value="active">사용</option><option value="deleted">지운 줄</option></select></label>}
                {supportsFinalAnswer && <label className="q-line-note"><input type="checkbox" checked={finalAnswer} disabled={editingDisabled || !!photoSteps || !step.text.trim() || !finalAnswer && step.text.trim().length > maxStepLength - 3}
                  onChange={event => updateStep(step.id, {text: event.target.checked ? `답: ${step.text.trim()}` : step.text.replace(finalAnswerPrefix, "")})} /> 최종 답</label>}
                {lineMessage && <p className="q-line-note" id={lineMessageId}>{lineMessage}</p>}
                {colorReview && <span className="q-line-note tutor-keyboard-review-label">{feedback?.label ?? "검토 전"}</span>}
              </li>;
            })}</ol></div>
            {inputMode === "handwriting" && workSteps.some(step => !step.id.startsWith("ink-image-") && step.state !== "deleted") &&
              <details className="q-extra q-transcription" open={workSteps.some(step => step.state === "uncertain") || undefined}>
                <summary>인식된 글자 확인·수정</summary>
                <textarea className="q-input" aria-label="인식한 풀이 수정" rows={5} disabled={editingDisabled}
                  value={workSteps.filter(step => !step.id.startsWith("ink-image-") && step.state !== "deleted").map(step => step.text).join("\n")}
                  onChange={event => {
                    correctedNotebookText.current = true;
                    const previous = workSteps.filter(step => !step.id.startsWith("ink-image-") && step.state !== "deleted");
                    const revised = event.target.value.split("\n").map((text,index): Step => ({id: previous[index]?.id ?? crypto.randomUUID(),text,
                      state: /[?□�]/.test(text) ? "uncertain" : "active"}));
                    setSteps([...revised, ...workSteps.filter(step => step.id.startsWith("ink-image-") || step.state === "deleted"), ...(drawingStep ? [drawingStep] : [])]);
                  }}/>
              </details>}
            <div ref={responseAnchor}>{hint && !tutoringFinished && <div className={`q-hint${hint.response.verification?.judgement === "incorrect" || hint.response.action === "error_hint" ? " is-error" : ""}`} aria-live="polite"><h4>{hint.response.visual_answer_review?.judgement === "correct" ? "최종 답은 맞아요 · 풀이 과정 확인" : hint.response.verification?.judgement === "incorrect" || hint.response.action === "error_hint" ? "다시 생각해 볼까요?" : `${teacherName} 선생님의 힌트`}</h4><TutorText text={hint.response.message} generated/></div>}
            {guidanceNotice && !tutoringFinished && !(padDirty && guidanceNotice.response.action === "tutor_complete") && <div className="q-notice" aria-live="polite"><h4>{guidanceNotice.response.action === "work_confirmation" ? "풀이 확인" : ["uncertain_step", "student_input_uncertain"].includes(guidanceNotice.response.reason) ? "인식된 글자를 확인해 주세요" : guidanceNotice.response.reason === "visual_partial_review" ? "풀이 검토를 보류했어요" : "검토 결과"}</h4><TutorText text={guidanceNotice.response.message} generated/></div>}
            </div>
            <form onSubmit={event => {event.preventDefault();void sendCurrent("submit");}} className="q-work-form">
              <div hidden={inputMode !== "keyboard"}>
              {drawing && <TutorVisualAnswer key={`${snapshot.id}-${drawing.kind}-${drawing.statistics?.mode ?? ""}`} drawing={drawing} {...drawingProps} />}
              <div className="q-entry-row">
                <label className="q-entry-field"><span className="q-sr-only">다음 풀이 한 줄</span><input className="q-input" value={entry} maxLength={10000} disabled={submittingDisabled} placeholder="다음 풀이 한 줄을 입력해 주세요" onChange={event => setEntry(event.target.value)}/></label>
              </div>
              </div>
              <div className="q-actions"><button className="q-button is-navy" disabled={submittingDisabled || tutoringFinished || !activePadDirty && !entry.trim() && !writtenSteps.some(s => s.state !== "deleted") && !studentText.trim()}>풀이 확인</button>
                <button type="button" className="q-button is-yellow" disabled={submittingDisabled || tutoringFinished || !activePadDirty && !hintIntent} onClick={() => { const intent = activePadDirty ? "hint" : hintIntent; if (intent) void sendCurrent(intent); }}>{inputMode === "handwriting" ? "도움받기" : hintIntent === "hint" ? "힌트 보기" : "다음 힌트 보기"}</button>
                {inputMode === "keyboard" && <button type="button" className="q-button is-outline" disabled={submittingDisabled || tutoringFinished || !studentText.trim() && (!hint || !hintIntent)} onClick={() => void send("more_help")}>질문·추가 도움</button>}
              </div>
              <TutorVoiceQuestion key={`voice-${snapshot.id}`} sessionId={snapshot.id} disabled={baseEditingDisabled || photoSteps !== null} onBusy={setVoiceBusy}
                onQuestion={async text => {
                  setStudentText(text);
                  if (questionDetails.current) questionDetails.current.open = true;
                  return sendCurrent("more_help", text);
                }}/>
              <details ref={questionDetails} className="q-extra"><summary>궁금한 점 물어보기</summary><textarea className="q-input" aria-label="궁금한 점과 내 생각" rows={3} maxLength={10000} value={studentText} disabled={editingDisabled} onChange={event => setStudentText(event.target.value)}/>
                {inputMode === "handwriting" && <button type="button" className="q-text-button" disabled={submittingDisabled || !studentText.trim()} onClick={() => void sendCurrent("more_help")}>질문 보내기</button>}
              </details>
            </form>
            {photoSteps && <div className="q-notice">확인할 사진 풀이가 있어요. <button className="q-text-button" type="button" onClick={() => setPhotoOpen(true)}>사진 풀이 확인</button></div>}

            {workSteps.some(step => step.state === "deleted") && <details className="q-extra"><summary>지운 풀이 줄 보기</summary>{workSteps.map(step => step.state === "deleted" && <p className="q-deleted" key={step.id}><span>{step.text}</span><button type="button" className="q-text-button" disabled={editingDisabled || !!photoSteps} onClick={() => updateStep(step.id,{state:"active"})}>복원</button></p>)}</details>}
          </>}
        </section>
        {manuallyEnded && <section className="q-notice" aria-live="polite"><h3>튜터링을 종료했어요</h3><p>작성한 풀이와 받은 도움을 저장했어요. 검토받지 않은 풀이는 정답으로 처리하지 않아요.</p><a className="q-text-button" href="#history/analysis">학습 기록 보기</a></section>}
        {verified && !manuallyEnded && <p className="q-notice">{solvedWithHelp ? "도움을 받아 현재 문제를 해결했어요." : "현재 문제의 풀이를 확인했어요."}</p>}
        {reviewedComplete && !manuallyEnded && <section className="q-notice" aria-live="polite"><h3>이번 문제의 튜터링을 마쳤어요</h3>
          <p>{solvedWithHelp ? "도움을 받아 완성한 풀이와 최종 답을 AI가 검토했어요." : "AI가 풀이와 최종 답을 검토했어요."}
            {(snapshot.state.hint_count ?? 0) > 0 && ` 힌트 ${snapshot.state.hint_count}회를 사용했어요.`}</p>
          {lastSubmission?.response.visual_learning_support?.some(need => need.status === "applied_with_help") &&
            <p className="q-caption">기억나지 않았던 공식은 안내 후 올바르게 적용했어요. 도움 없이 기억하고 적용할 수 있는지는 다음 복습에서 확인해요.</p>}
          <a href="#tutor/new" className="q-text-button">새 문제 풀기</a>
          <p className="q-caption">풀이를 수정하면 다시 확인할 수 있어요. 정답과 해설도 언제든 볼 수 있어요.</p>
        </section>}
        {(!independentAttempt || !canSubmit || verified || reviewedComplete || alternative) && <details className="q-next-learning" open={verified || reviewedComplete || alternative || !canSubmit}><summary>개념 보충과 다음 학습</summary><LearningPathPanel snapshot={snapshot} verified={verified} alternative={alternative} disabled={disabled || requiresTarget || !!retry || readingPhoto || !!photoSteps} loginUrl={loginUrl} origin={origin}/></details>}
        {retry && !pending && <section className="q-card"><h3>{running ? "선생님이 확인하고 있어요" : "이전 요청을 확인해 주세요"}</h3><p className="q-caption">입력한 풀이와 요청은 유지돼요. 같은 요청을 다시 확인하면 중복 제출하지 않아요.</p><div className="q-actions"><button className="q-button" type="button" onClick={() => void load(true)}>저장 상태 확인</button>{!running && <button className="q-button is-yellow" type="button" disabled={!canSubmit} onClick={() => void send(retry.body.intent,retry)}>같은 요청 다시 시도</button>}</div>
          {snapshot.pending_request?.status === "failed" && !running && <button className="q-text-button" type="button" disabled={!canSubmit} onClick={() => {setSteps(retry.body.steps.length ? retry.body.steps : [newStep()]);setStudentText(retry.body.student_text);store(`${storagePrefix}:ignored`,retry.body.request_id);store(`${storagePrefix}:pending`,null);setRetry(null);setError("");}}>입력 수정하기</button>}
        </section>}
        <details className="q-card q-history" hidden onToggle={e => setHistoryOpen(e.currentTarget.open)}><summary>이전 풀이와 안내 보기</summary>
          {arrival !== null && <p className="q-caption">이번 응답 도착 · {arrival.toFixed(1)}초</p>}
          {historyOpen && <ol className="tutor-event-list">{[...(snapshot.events ?? [])].reverse().map((event) => {
              const summary = verdict(event, independentAttempt && event.intent === "submit");
              const title = [responseLabels[event.response.action], summary.label].filter(Boolean).join(" · ") || "풀이 안내";
              const metrics = Object.entries(event.response.usage ?? {}).filter(([, value]) => typeof value === "number");
              return <li key={event.id} className="tutor-event"><div className="solution-meta">{timeLabel(event.created_at)} · {event.intent === "submit" && independentAttempt ? "풀이 확인" : intentLabel[event.intent]}</div>
                {(event.student_text || event.steps?.length > 0) && <details className="tutor-details"><summary>이때 제출한 풀이·생각</summary>
                  {event.steps?.map((step, index) => <p key={step.id} className={step.state === "deleted" ? "tutor-deleted" : ""}>{index + 1}. {drawingSummary(step.text) ?? (step.text || "읽기 확인 필요")}{step.state === "uncertain" ? " · 확인 필요" : step.state === "deleted" ? " · 지운 줄" : ""}</p>)}
                  {event.student_text && <p>{event.student_text}</p>}</details>}
                {event.response && <>
                  <p className={`tutor-verdict ${summary.tone}`}>{title}</p>
                  <TutorText text={event.response.message} generated />
                  <VisualDiagnosisDetails event={event} />
                  {event.response.output_verification && <p className="solution-help">{
                    event.response.output_verification.scope === "unsupported" && event.response.output_verification.status === "replaced"
                      ? "답 공개를 제한하는 기준에 따라 안내를 바꿨어요. 이 문제는 자동 판정 범위 밖이에요." :
                    event.response.output_verification.status === "checked" ? "표시된 지원 수식·답을 계산 근거와 대조했어요. 문장 설명은 함께 확인해 주세요." :
                    event.response.output_verification.status === "replaced" ? "확인 기준에 맞지 않은 출력을 계산 근거에 따라 바꿨어요." :
                    event.response.output_verification.status === "not_verified" ? "모델 안내의 수학 내용은 도구로 검증하지 못했어요." :
                    event.response.output_verification.status === "ai_review" ? "그림 조건·풀이 검토는 AI 의견이며, 지원하는 숫자 계산만 별도로 확인해요." : "대조할 수식·답이 없는 안내예요."
                  }</p>}
                  {(event.response.model || metrics.length > 0) && <details className="tutor-details tutor-metrics"><summary>응답 정보</summary>{event.response.model && <p>모델: {event.response.model}</p>}
                    {metrics.map(([key, value]) => <p key={key}>{metricLabels[key] ?? key}: {typeof value === "number" ? Number(value.toFixed(3)) : String(value)}</p>)}</details>}</>}
              </li>;
            })}</ol>}
</details>
        <details className="q-card q-extra" hidden><summary>문제 유형별 입력 방법</summary>            <p className="solution-help">{independentAttempt ? "먼저 도움 없이 풀어보세요. 막히면 도움을 요청할 수 있어요." : "풀이를 아직 시작하지 않았다면 바로 첫 힌트를 요청해도 돼요."} 수정한 줄은 다시 제출하면 새 기록으로 남아요.</p>
            {!independentAttempt && snapshot.target_selection?.work_instruction && <p className="solution-help">{snapshot.target_selection.work_instruction}</p>}
            {!independentAttempt && wordProblem && <p className="solution-help">{consecutiveProblem
              ? "수 하나를 문자로 두고, 첫 줄에 각 수를 더한 등식을 적어 주세요. 마지막 줄에는 문제에서 묻는 수를 적고, 여러 수는 쉼표로 구분해 주세요."
              : "구할 수를 문자 하나로 두고, 첫 풀이 줄에 문장의 관계를 나타내는 등식을 적어 주세요. 다음 줄부터 식을 풀면 돼요."}</p>}
            {!independentAttempt && blankProblem && <p className="solution-help">빈칸을 문자로 놓고, 마지막 줄에 구한 수를 적어 주세요.</p>}
            {!independentAttempt && correctedCalculation && <p className="solution-help">잘못 계산한 식 → 처음 수 → 바르게 계산한 최종 답 순서로 적어 주세요.</p>}
            {["expression_recovery", "linear_equation_transform", "linear_inequality"].includes(snapshot.target_selection?.status ?? "") &&
              <p className="solution-help">{snapshot.target_selection?.message}</p>}
            {!independentAttempt && snapshot.target_selection?.status === "substitution" &&
              <p className="solution-help">문자마다 주어진 값을 넣은 전체 식을 적고 계산해 보세요. 음수와 분수는 괄호로 묶어 넣을 수 있어요.</p>}
            {!independentAttempt && snapshot.target_selection?.status === "rational_order" && !snapshot.target_selection.work_instruction &&
              <p className="solution-help">{snapshot.target_selection.order_type_code === "7102013"
                ? "빈칸에 넣을 부등호를 적거나, 두 수를 부등호로 연결해 주세요."
                : snapshot.target_selection.order_type_code === "7102014"
                  ? "수들을 문제에서 요구한 순서로 적고 쉼표로 구분해 주세요."
                  : "문장의 양쪽 경계를 부등호로 연결해 한 줄에 범위를 적어 주세요."}</p>}
            {snapshot.target_selection?.status === "integer_arithmetic" &&
              <p className="solution-help">계산한 식을 한 줄씩 적거나 등호로 이어 써도 돼요. 마지막에는 정수로 답을 적어 주세요.</p>}
            {snapshot.target_selection?.status === "rational_arithmetic" &&
              <p className="solution-help">계산한 식을 한 줄씩 적거나 등호로 이어 써도 돼요. 마지막에는 정수, 분수 또는 소수로 답을 적어 주세요.</p>}
            {independentAttempt && <p className="solution-notice">풀이 제출은 자동 힌트 없이 확인해요. 힌트나 답·해설을 요청하면 도움받은 기록을 남기고, 풀이를 완료하면 다음 학습으로 이어가요. 도움 없이 성공한 기록과는 구분돼요.</p>}
</details>
      </div></div>
      <QuestionDialog open={photoOpen} title="풀이 사진 첨부" locked={readingPhoto} close={() => setPhotoOpen(false)}>
        {photoError && <p className="q-dialog-error" role="alert">{photoError}</p>}
        <p className="q-caption">손으로 쓴 풀이를 한 줄씩 읽어요. 원본과 비교하고 사용할 줄을 확인해 주세요.</p>
        <TutorWorkPhoto key={`work-photo-${snapshot.id}`} sessionId={snapshot.id} revision={snapshot.revision} loginUrl={loginUrl} disabled={editingDisabled && !readingPhoto} reviewing={photoSteps !== null} onReading={setReadingPhoto} onRead={setPhotoSteps}/>
        {photoSteps && <><ol className="q-photo-lines">{photoSteps.map((step,index) => <li key={step.id}><label className="q-label">풀이 {index+1}<input className="q-input" value={step.text} maxLength={10000} onChange={event => updateStep(step.id,{text:event.target.value})}/></label><label className="q-label">줄 상태<select className="q-input" value={step.state} onChange={event => updateStep(step.id,{state:event.target.value as Step["state"]})}><option value="active">사용</option><option value="uncertain">확인 필요</option><option value="deleted">지운 줄</option></select></label></li>)}</ol>
          <div className="q-actions"><button type="button" className="q-button is-yellow" onClick={() => adoptPhoto(false)}>풀이에 추가</button><button type="button" className="q-button" onClick={() => adoptPhoto(true)}>기존 줄 대신 사용</button><button type="button" className="q-button" onClick={() => {setPhotoSteps(null);setPhotoOpen(false);}}>취소</button></div>
        </>}
      </QuestionDialog>
    </>}
  </div>;
}
