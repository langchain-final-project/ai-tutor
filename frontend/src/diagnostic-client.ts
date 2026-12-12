import { useEffect, useRef, useState } from 'react';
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
  if (failureStatus(error) === 401)
    return '로그인이 만료됐어요. 다시 로그인해 주세요.';
  if (error && typeof error === 'object' && 'detail' in error && typeof error.detail === 'string')
    return error.detail;
  return error instanceof Error ? error.message : '요청을 완료하지 못했어요. 다시 시도해 주세요.';
}
async function loadRecords(api: DiagnosticTransport, assessmentId?: string, conceptId?: string, typeCode?: string) {
  if (!assessmentId) return api.get<Diagnostic[]>('/diagnostics');
  let value = await api.get<Diagnostic>(`/diagnostics/${assessmentId}`);
  if ((conceptId || typeCode) && value.phase === 'remediation'
      && (!typeCode || !value.types.find(type => type.code === typeCode)?.completed)) {
    value = await api.post<Diagnostic>(`/diagnostics/${assessmentId}/next`, {
      expected_revision: value.revision, ...(conceptId ? {concept_id: conceptId} : {}), ...(typeCode ? {type_code: typeCode} : {}),
    });
  }
  return [value];
}
const newId = () => `diagnostic_${Date.now().toString(36)}_${Math.random().toString(36).slice(2,14)}`;
export function useDiagnostic(api: DiagnosticTransport, assessmentId?: string, conceptId?: string, typeCode?: string) {
  const [records, setRecords] = useState<Diagnostic[]>([]);
  const [active, setActive] = useState<Diagnostic | null>(null);
  const [answer, setAnswer] = useState('');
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
      const values = await loadRecords(api, assessmentId, conceptId, typeCode);
      if (!mounted.current) return;
      setRecords(values); setActive(old => values.find(v => v.id === (assessmentId ?? old?.id)) ?? null);
      pending.current = null; setRetrying(false); setAnswer(''); setStale(false);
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
        apply(await api.post<Diagnostic>(`/diagnostics/${assessment}/answers`, payload));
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
    if (!active || stale) return;
    const payload = { expected_revision: active.revision, ...(conceptId ? { concept_id: conceptId } : {}), ...((selectedType ?? typeCode) ? {type_code: selectedType ?? typeCode} : {}) };
    await run(async () => apply(await api.post<Diagnostic>(`/diagnostics/${active.id}/next`, payload)));
  }
  return {records, active, answer, busy, error, refresh, submit, next, stale,
    retrying, setAnswer,
    select(value: Diagnostic | null) { if (!lock.current) { pending.current = null; setRetrying(false); setAnswer(''); setError(''); setStale(false); setActive(value); } },
  };
}
