import { useEffect, useRef, useState } from 'react';
import type { LevelRemediation } from '../level-test/api';
export type Diagnostic = {
  id: string; revision: number; grade: number; semester: number; phase: string;
  coverage: {unsupported_types: {type_code: string; reason: string}[]};
  blocked_reason?: string | null;
  current: null | {id: string; type_code: string; type_name: string; question_text: string;
    concept_ids?: string[];
    geometry_image?: {subquestion?: number | null};
    diagnostic_difficulty?: {requested_level: number; effective_level: number | null; basis: string}};
  types: {code: string; name: string; level: number; streak: number; completed: boolean; answered: number}[];
  last_result?: null | {correct: boolean; streak: number; next_level: number; type_completed: boolean; type_code?: string};
  remediation?: LevelRemediation | null;
};
export type DiagnosticTransport = {
  get<T>(path: string): Promise<T>;
  post<T>(path: string, body: unknown): Promise<T>;
};
function failureMessage(error: unknown): string {
  if (error && typeof error === 'object' && 'status' in error && error.status === 401)
    return '로그인이 만료됐어요. 다시 로그인해 주세요.';
  if (error && typeof error === 'object' && 'detail' in error && typeof error.detail === 'string')
    return error.detail;
  return error instanceof Error ? error.message : '요청을 완료하지 못했어요. 다시 시도해 주세요.';
}
const newId = () => `diagnostic_${Date.now().toString(36)}_${Math.random().toString(36).slice(2,14)}`;
async function loadFocused(api: DiagnosticTransport, assessment: string, conceptId?: string, typeCode?: string) {
    let value = await api.get<Diagnostic>(`/diagnostics/${encodeURIComponent(assessment)}`);
    if ((conceptId || typeCode) && value.phase === 'remediation'
        && (!typeCode || !value.types.find(type => type.code === typeCode)?.completed)) {
      value = await api.post<Diagnostic>(`/diagnostics/${assessment}/next`, {
        expected_revision: value.revision, ...(conceptId ? {concept_id: conceptId} : {}), ...(typeCode ? {type_code: typeCode} : {}),
      });
    }
    return value;
  }

export function useDiagnostic(api: DiagnosticTransport, assessment?: string, conceptId?: string, typeCode?: string) {
  const [records, setRecords] = useState<Diagnostic[]>([]);
  const [active, setActive] = useState<Diagnostic | null>(null);
  const [answer, setAnswer] = useState('');
  const [busy, setBusy] = useState(true);
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  const mounted = useRef(true);
  const pending = useRef<{assessment: string; request_id: string; item_id: string; expected_revision: number; answer: string} | null>(null);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  async function run(task: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError('');
    try { await task(); } catch (e) { if (mounted.current) setError(failureMessage(e)); }
    finally { lock.current = false; if (mounted.current) setBusy(false); }
  }
  const apply = (value: Diagnostic) => {
    if (!mounted.current) return;
    setActive(value); setRecords(list => list.map(v => v.id === value.id ? value : v));
    setAnswer(''); pending.current = null; setRetrying(false);
  };
  async function refresh() {
    await run(async () => {
      if (assessment) {
        apply(await loadFocused(api, assessment, conceptId, typeCode));
        return;
      }
      const values = await api.get<Diagnostic[]>('/diagnostics');
      if (!mounted.current) return;
      setRecords(values); setActive(old => old ? values.find(v => v.id === old.id) ?? null : null);
      pending.current = null; setRetrying(false); setAnswer('');
    });
  }
  useEffect(() => {
    let live = true;
    const request = assessment
      ? loadFocused(api, assessment, conceptId, typeCode).then(value => { if (live) setActive(value); })
      : api.get<Diagnostic[]>('/diagnostics').then(values => { if (live) setRecords(values); });
    request
      .catch(e => { if (live) setError(failureMessage(e)); })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [api, assessment, conceptId, typeCode]); // account- and route-scoped parent remounts this screen
  async function submit() {
    if (!active?.current || !answer.trim()) return;
    await run(async () => {
      const body = pending.current ?? {assessment: active.id, request_id: newId(), item_id: active.current!.id,
        expected_revision: active.revision, answer};
      pending.current = body; setRetrying(true);
      const {assessment, ...payload} = body;
      try {
        apply(await api.post<Diagnostic>(`/diagnostics/${assessment}/answers`, payload));
      } catch (error) {
        if (error && typeof error === 'object' && 'status' in error && [409, 422].includes(Number(error.status))) {
          pending.current = null;
          if (mounted.current) setRetrying(false);
        }
        throw error;
      }
    });
  }
  async function next(concept?: string) {
    if (!active) return;
    await run(async () => apply(await api.post<Diagnostic>(`/diagnostics/${active.id}/next`, {
      expected_revision: active.revision,
      ...(concept ? { concept_id: concept } : {}),
      ...(typeCode ? { type_code: typeCode } : {}),
    })));
  }
  return {records, active, answer, busy, error, refresh, submit, next,
    retrying, setAnswer,
    select(value: Diagnostic | null) { if (!lock.current) { pending.current = null; setRetrying(false); setAnswer(''); setError(''); setActive(value); } },
  };
}
