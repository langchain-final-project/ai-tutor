// Narrow signatures keep the web and native React types out of each other's bundles.
type Hooks = {
  useState<T>(initial:T): [T, (value:T | ((previous:T) => T)) => void];
  useRef<T>(initial:T): {current:T};
  useEffect(effect:() => void | (() => void), deps:readonly unknown[]): void;
};
import type { LevelTestRemediation } from './level-test-api';
export type Diagnostic = {
  id: string; revision: number; grade: number; semester: number; phase: string;
  coverage: {source?: string; unsupported_types: {type_code: string; reason: string}[]};
  blocked_reason?: string | null;
  current: null | {id: string; type_code: string; type_name: string; question_text: string;
    concept_ids?: string[];
    geometry_image?: {subquestion?: number | null};
    diagnostic_difficulty?: {requested_level: number; effective_level: number | null; basis: string}};
  types: {code: string; name: string; level: number; streak: number; completed: boolean; answered: number}[];
  last_result?: null | {correct: boolean; streak: number; next_level: number; type_completed: boolean; type_code?: string};
  remediation?: LevelTestRemediation | null;
};
export type DiagnosticTransport = {
  get<T>(path: string): Promise<T>;
  post<T>(path: string, body: unknown): Promise<T>;
};
function failureStatus(error: unknown) {
  return error && typeof error === 'object' && 'status' in error ? error.status : undefined;
}
function failureMessage(error: unknown): string {
  switch (failureStatus(error)) {
    case 401: return '로그인이 만료됐어요. 다시 로그인해 주세요.';
    case 404: return '이 보충 학습 기록을 찾을 수 없어요.';
    case 409: return '학습 기록이 바뀌었어요. 새로고침해 주세요.';
    case 503: return '보충 학습에 잠시 연결할 수 없어요. 조금 뒤에 다시 시도해 주세요.';
  }
  if (error && typeof error === 'object' && 'detail' in error && typeof error.detail === 'string'
    && /[가-힣]/.test(error.detail)) return error.detail;
  if (error instanceof Error && /[가-힣]/.test(error.message)) return error.message;
  return '연결 상태를 확인하고 다시 시도해 주세요.';
}
async function loadRecords(api: DiagnosticTransport, assessmentId?: string, conceptId?: string, typeCode?: string) {
  if (!assessmentId) return api.get<Diagnostic[]>('/diagnostics');
  let value = await api.get<Diagnostic>(`/diagnostics/${encodeURIComponent(assessmentId)}`);
  // Only initial entry through a specific deep link may open a question.
  const matches = value.current && (!typeCode || value.current.type_code === typeCode)
    && (!conceptId || value.current.concept_ids?.includes(conceptId));
  if (!matches && (conceptId || typeCode) && value.phase === 'remediation'
      && (!typeCode || !value.types.find(type => type.code === typeCode)?.completed)) {
    value = await api.post<Diagnostic>(`/diagnostics/${encodeURIComponent(assessmentId)}/next`, {
      expected_revision: value.revision, ...(conceptId ? {concept_id: conceptId} : {}), ...(typeCode ? {type_code: typeCode} : {}),
    });
  }
  return [value];
}
const newId = () => `diagnostic_${Date.now().toString(36)}_${Math.random().toString(36).slice(2,14)}`;
// Inject the host hooks so Metro never loads the browser's second React runtime.
export function createDiagnosticHook({useEffect, useRef, useState}: Hooks) {
return function useDiagnostic(api: DiagnosticTransport, assessmentId?: string, conceptId?: string, typeCode?: string) {
  const [records, setRecords] = useState<Diagnostic[]>([]);
  const [active, setActive] = useState<Diagnostic | null>(null);
  const [answer, setAnswer] = useState('');
  const [previousAnswer, setPreviousAnswer] = useState('');
  const [busy, setBusy] = useState(true);
  const [retrying, setRetrying] = useState(false);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  const mounted = useRef(true);
  const pending = useRef<{assessment: string; request_id: string; item_id: string; expected_revision: number; answer: string} | null>(null);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  async function run(task: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError('');
    try { await task(); } catch (e) {
      if (mounted.current) {
        if (failureStatus(e) === 409) setStale(true);
        setError(failureMessage(e));
      }
    }
    finally { lock.current = false; if (mounted.current) setBusy(false); }
  }
  const apply = (value: Diagnostic) => {
    if (!mounted.current) return;
    setActive(value); setRecords(list => list.map(v => v.id === value.id ? value : v));
    setAnswer(''); pending.current = null; setRetrying(false); setStale(false);
  };
  async function refresh() {
    await run(async () => {
      // Refresh is a read, even on a deep link. Never generate the next item.
      const values = await loadRecords(api, assessmentId);
      if (!mounted.current) return;
      const latest = values.find(v => v.id === (assessmentId ?? active?.id)) ?? null;
      if (active && (!latest || !Number.isSafeInteger(latest.revision) || latest.revision < active.revision
        || !(latest.current === null || latest.current?.id))) {
        setError('최신 기록을 확인하지 못했어요. 입력한 답은 그대로 남아 있어요.');
        return;
      }
      const sameItem = active?.current && active.current.id === latest?.current?.id;
      setRecords(values);
      setActive(latest);
      setStale(false);
      if (!sameItem || pending.current?.expected_revision !== latest?.revision) {
        pending.current = null;
        setRetrying(false);
      }
      if (!sameItem && answer) {
        setPreviousAnswer(answer);
        setAnswer('');
      }
    });
  }
  useEffect(() => {
    let live = true;
    loadRecords(api, assessmentId, conceptId, typeCode).then(values => {
      if (!live) return;
      setRecords(values);
      if (assessmentId) setActive(values[0] ?? null);
    })
      .catch(e => { if (live) setError(failureMessage(e)); })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [api, assessmentId, conceptId, typeCode]); // account-scoped parent remounts this screen
  async function submit() {
    const current = active?.current;
    if (!active || !current || stale || !answer.trim()) return;
    await run(async () => {
      const body = pending.current ?? {assessment: active.id, request_id: newId(), item_id: current.id,
        expected_revision: active.revision, answer};
      pending.current = body; setRetrying(true);
      const {assessment, ...payload} = body;
      try {
        apply(await api.post<Diagnostic>(`/diagnostics/${encodeURIComponent(assessment)}/answers`, payload));
      } catch (failure) {
        const status = failureStatus(failure);
        if (status === 422 || status === 409) {
          pending.current = null;
          if (mounted.current) setRetrying(false);
        }
        throw failure;
      }
    });
  }
  async function next(conceptId?: string, selectedType?: string) {
    if (!active || stale || retrying || answer.trim()) return;
    const payload = { expected_revision: active.revision, ...(conceptId ? { concept_id: conceptId } : {}), ...((selectedType ?? typeCode) ? {type_code: selectedType ?? typeCode} : {}) };
    await run(async () => apply(await api.post<Diagnostic>(`/diagnostics/${encodeURIComponent(active.id)}/next`, payload)));
  }
  return {records, active, answer, busy, error, refresh, submit, next, stale,
    retrying, setAnswer, previousAnswer,
    select(value: Diagnostic | null) { if (!lock.current) { pending.current = null; setRetrying(false); setAnswer(''); setError(''); setStale(false); setPreviousAnswer(''); setActive(value); } },
  };
};
}
