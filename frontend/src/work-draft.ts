import type { TutorTurn } from "./api/tutorSession";
import type { Step } from "./api/solutionFlow";
import type { InkPageCache } from "./notebook-regions";
import { sameWork } from "./work-document.ts";

export type InkState = { cache: InkPageCache[]; conflicts: Record<string, string> };
export const emptyInk = (): InkState => ({ cache: [], conflicts: {} });
export type Draft = {
  steps: Step[]; studentText: string; entry?: string; inputMode?: "handwriting" | "keyboard";
  ink?: InkState; revision?: number; photoSteps?: Step[] | null;
  notebookRequest?: string;
};

// 새로고침으로 이전 초안이 최신 입력으로 잘못 저장되는 상황 방지
// 버전 없는 이전 초안은 새 세션에서만 복원
export function needsDraftChoice(draft: Draft | null, server: Draft, dirty: boolean) {
  if (draft && (draft.revision ?? 0) === server.revision) return false;
  if (dirty) return true;
  if (!draft) return false;
  const rows = draft.steps.filter(row => row.text.trim() || row.state === "uncertain");
  return !!(draft.entry?.trim() || draft.photoSteps?.length || Object.keys(draft.ink?.conflicts ?? {}).length ||
    (draft.studentText?.trim() && draft.studentText.trim() !== server.studentText.trim()) ||
    (rows.length && !sameWork(rows, server.steps)) ||
    (draft.notebookRequest && draft.notebookRequest !== server.notebookRequest));
}

export function dirtyNotebook(prefix: string) {
  try { return JSON.parse(localStorage.getItem(prefix + ":notebook") ?? "null")?.dirty === true; }
  catch { return false; }
}

export function discardDraft(prefix: string) {
  try {
    for (const suffix of [":draft", ":notebook"]) {
      localStorage.removeItem(prefix + suffix);
      sessionStorage.removeItem(prefix + suffix);
    }
    return true;
  } catch { return false; }
}

// 이전 영역이 삭제된 줄로 오인되지 않도록 인식 기준과 사용자 편집 내용을 함께 저장·복원
function validRows(rows: unknown): rows is Step[] {
  return Array.isArray(rows) && rows.every((s: Step) => s && typeof s.id === "string" && s.id.length > 0 &&
    typeof s.text === "string" && ["active","uncertain","deleted"].includes(s.state) &&
    (s.source === undefined || ["keyboard","photo","handwriting","corrected"].includes(s.source))) &&
    new Set(rows.map(s => s.id)).size === rows.length;
}

export type Pending = { body: TutorTurn; startedAt: number; stepSources?: boolean; fromServer?: boolean };

export function validPending(value: unknown): value is Pending {
  const pending = value as Pending | null;
  const turn = pending?.body;
  return !!turn && typeof turn.request_id === "string" && !!turn.request_id.trim() &&
    Number.isSafeInteger(turn.expected_revision) && turn.expected_revision >= 0 &&
    ["submit", "answer", "hint", "more_help"].includes(turn.intent) &&
    typeof turn.student_text === "string" && validRows(turn.steps) && Number.isFinite(pending.startedAt) &&
    (turn.notebook === undefined || (Array.isArray(turn.notebook) && turn.notebook.length <= 5 &&
      turn.notebook.every(page => page && typeof page.id === "string" &&
        typeof page.data_url === "string" && page.data_url.startsWith("data:image/png;base64,"))));
}

// 복원과 이탈 시 같은 형식 검사로 손상된 초안의 재전송과 새 질문 차단 방지
export function readPending(prefix: string, onCorrupt?: () => void): Pending | null {
  const key = prefix + ":pending";
  let raw: string | null;
  try { raw = sessionStorage.getItem(key); }
  catch { onCorrupt?.(); return null; }
  if (raw === null) return null;
  try {
    const value: unknown = JSON.parse(raw);
    if (validPending(value)) return value;
  } catch { /* 손상된 원문은 아래에서 별도 보관 */ }
  onCorrupt?.();
  try {
    sessionStorage.setItem(key + ":damaged", raw);
    sessionStorage.removeItem(key);
  } catch { /* 백업 실패 시 원문 보존 */ }
  return null;
}

export function loadDraft(prefix: string, onCorrupt?: () => void): Draft | null {
  const key = prefix + ":draft";
  let raw: string | null = null;
  function damaged() {
    onCorrupt?.();
    if (raw && onCorrupt) {
      try { localStorage.setItem(key + ":damaged", raw); } catch { /* 서버에서 복원 가능 */ }
    }
    return null;
  }
  try {
    raw = localStorage.getItem(key) ?? sessionStorage.getItem(key);
    if (raw === null) return null;
    const draft: Draft = JSON.parse(raw);
    if (!draft || !validRows(draft.steps)) return damaged();
    let repaired = false;
    if (typeof draft.studentText !== "string") { draft.studentText = ""; repaired = true; }
    if (draft.entry !== undefined && typeof draft.entry !== "string") { delete draft.entry; repaired = true; }
    if (draft.inputMode !== undefined && !["keyboard", "handwriting"].includes(draft.inputMode)) {
      delete draft.inputMode;
      repaired = true;
    }
    if (draft.photoSteps != null && !validRows(draft.photoSteps)) { delete draft.photoSteps; repaired = true; }
    if (draft.revision !== undefined && (!Number.isSafeInteger(draft.revision) || draft.revision < 0)) {
      delete draft.revision;
      repaired = true;
    }
    if (!draft.ink) draft.ink = emptyInk();
    if (!Array.isArray(draft.ink.cache) || !draft.ink.cache.every(page => page && typeof page.pageId === "string") ||
        !draft.ink.conflicts || typeof draft.ink.conflicts !== "object" || Array.isArray(draft.ink.conflicts) ||
        !Object.entries(draft.ink.conflicts).every(([id, text]) =>
          typeof text === "string" && draft.steps.some(step => step.id === id))) {
      draft.ink = emptyInk();
      repaired = true;
    }
    if (repaired) damaged();
    return draft;
  } catch { return damaged(); }
}
export function saveDraft(prefix: string, draft: Draft | null) {
  const key = prefix + ":draft";
  try {
    if (draft) {
      const saved = loadDraft(prefix);
      if (saved?.revision !== undefined && draft.revision !== undefined && saved.revision > draft.revision) return false;
      localStorage.setItem(key, JSON.stringify(draft));
    }
    else localStorage.removeItem(key);
    return true;
  } catch { return false; }
}
