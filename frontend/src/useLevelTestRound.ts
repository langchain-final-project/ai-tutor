import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { ApiError } from "./auth";
import { levelTestApi, levelTestMessage, levelTestRequestId, type LevelTestDraft, type LevelTestRound } from "./level-test-api";
import { isSessionClosed } from "./web-session";

type SaveStatus = "saved" | "waiting" | "saving" | "failed" | "restored" | "conflict";
type Drafts = Record<string, LevelTestDraft>;
export type LevelTestLeaveGuard = RefObject<(() => boolean) | null>;

function restoreDrafts(key: string, round: LevelTestRound): Drafts {
  if (round.state !== "in_progress") return {};
  const drafts: Drafts = {};
  try {
    const stored = JSON.parse(window.sessionStorage.getItem(key) ?? "null");
    for (const item of round.items) {
      const draft = stored?.[item.id];
      if (draft?.item_id !== item.id || typeof draft.answer !== "string" || draft.answer.length > 1000
        || !Number.isSafeInteger(draft.expected_version) || draft.expected_version < 0
        || draft.answer === item.answer) continue;
      drafts[item.id] = { item_id: item.id, answer: draft.answer, expected_version: draft.expected_version };
    }
  } catch {
    // 저장소를 읽을 수 없거나 초안이 손상된 경우 서버 답안 사용
  }
  return drafts;
}

function findConflict(round: LevelTestRound, drafts: Drafts) {
  return round.items.find(item => drafts[item.id] && drafts[item.id].expected_version !== item.version);
}

export function useLevelTestRound(initialRound: LevelTestRound, loginUrl: string, userId: string, canLeave: LevelTestLeaveGuard) {
  // 같은 탭에서도 학생과 회차별로 미저장 답안을 분리
  const storageKey = `didgo.learning.answer.v1:${userId}:level-test:${initialRound.id}`;
  const [round, setRound] = useState(initialRound);
  const [drafts, setDrafts] = useState(() => restoreDrafts(storageKey, initialRound));
  const [saveStatus, setSaveStatus] = useState<SaveStatus>(() =>
    findConflict(round, drafts) ? "conflict" : Object.keys(drafts).length ? "restored" : "saved");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const current = useRef(round);
  const pending = useRef(drafts); // 문항별 최신 입력
  const unconfirmed = useRef<LevelTestDraft | null>(null); // 서버 응답을 받지 못한 직전 요청 원본
  const saving = useRef<Promise<boolean> | null>(null); // 자동 저장과 제출이 기다리는 공통 작업
  const debounce = useRef<number | null>(null);
  const submittingRef = useRef(false);
  const submitRequest = useRef<{ body: string; id: string } | null>(null);

  // 이전 화면의 늦은 응답이 새 답안을 지우지 않도록 현재 열린 회차에서만 백업 갱신
  useEffect(() => {
    try {
      if (Object.keys(drafts).length) window.sessionStorage.setItem(storageKey, JSON.stringify(drafts));
      else window.sessionStorage.removeItem(storageKey);
    } catch {
      // 저장 공간 부족 시에도 메모리의 답안과 이탈 경고 유지
    }
  }, [drafts, storageKey]);

  const applyRound = useCallback((next: LevelTestRound) => {
    current.current = next;
    setRound(next);
    if (next.state === "submitted") {
      pending.current = {};
      unconfirmed.current = null;
      setDrafts({});
      setSaveStatus("saved");
    }
  }, []);

  const cancelDebounce = useCallback(() => {
    if (debounce.current !== null) window.clearTimeout(debounce.current);
    debounce.current = null;
  }, []);

  const reconcileConflict = useCallback(async () => {
    const latest = await levelTestApi.round(current.current.id);
    unconfirmed.current = null;
    if (latest.state === "submitted") {
      applyRound(latest);
      setError("이미 제출된 회차예요. 먼저 제출한 답안과 결과를 보여드려요.");
      return;
    }
    const remaining = { ...pending.current };
    for (const item of latest.items) {
      const seen = current.current.items.find(previous => previous.id === item.id);
      if (!seen) continue;
      const draft = remaining[item.id] ?? { item_id: item.id, answer: seen.answer, expected_version: seen.version };
      if (draft.answer === item.answer) delete remaining[item.id];
      else if (draft.expected_version !== item.version) remaining[item.id] = draft;
    }
    pending.current = remaining;
    setDrafts(remaining);
    applyRound(latest);
    setSaveStatus(findConflict(latest, remaining) ? "conflict" : Object.keys(remaining).length ? "waiting" : "saved");
  }, [applyRound]);

  const persistDraft = useCallback(async (draft: LevelTestDraft) => {
    // 응답 유실 시 이전 요청을 그대로 재전송한 뒤 확인된 버전으로 새 답안 저장
    unconfirmed.current = draft;
    const next = await levelTestApi.save(current.current.id, draft);
    unconfirmed.current = null;
    const saved = next.items.find(item => item.id === draft.item_id);
    const remaining = { ...pending.current };
    const newer = remaining[draft.item_id];
    if (newer && newer !== draft && saved && newer.answer !== saved.answer) {
      remaining[draft.item_id] = { ...newer, expected_version: saved.version };
    } else {
      delete remaining[draft.item_id];
    }
    pending.current = remaining;
    setDrafts(remaining);
    // 제출 전 검토 중인 다른 문항이 바뀌지 않도록 PATCH 대상 문항만 갱신
    applyRound({ ...next, items: current.current.items.map(item => item.id === saved?.id ? saved : item) });
  }, [applyRound]);

  const save = useCallback((): Promise<boolean> => {
    cancelDebounce();
    if (saving.current) return saving.current;
    if (submittingRef.current || current.current.state === "submitted") return Promise.resolve(true);
    if (isSessionClosed() || findConflict(current.current, pending.current)) return Promise.resolve(false);
    if (!Object.keys(pending.current).length) return Promise.resolve(true);

    const run = (async () => {
      setSaveStatus("saving");
      setError("");
      try {
        let draft = unconfirmed.current ?? Object.values(pending.current)[0];
        while (draft && !submittingRef.current) {
          if (isSessionClosed()) return false;
          await persistDraft(draft);
          draft = Object.values(pending.current)[0];
        }
        setSaveStatus(Object.keys(pending.current).length ? "waiting" : "saved");
        return true;
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 401) location.replace(loginUrl);
        if (failure instanceof ApiError && failure.status === 409) {
          try {
            await reconcileConflict();
            return !Object.keys(pending.current).length;
          } catch {
            setSaveStatus("failed");
          }
        } else {
          setSaveStatus("failed");
        }
        return false;
      } finally {
        saving.current = null;
      }
    })();
    saving.current = run;
    return run;
  }, [cancelDebounce, loginUrl, persistDraft, reconcileConflict]);

  const hasDrafts = Object.keys(drafts).length > 0;
  useEffect(() => {
    if (!hasDrafts) return;
    // 화면 이동과 탭 닫기에 같은 이탈 조건을 적용하고 계정 종료 시에는 경고 생략
    const shouldWarn = () => !isSessionClosed() && Object.keys(pending.current).length > 0;
    function warnOnClose(event: BeforeUnloadEvent) {
      if (!shouldWarn()) return;
      event.preventDefault();
      event.returnValue = true;
    }
    canLeave.current = () => !shouldWarn() || window.confirm("서버에 저장되지 않은 답이 있어요. 이 페이지를 나가시겠어요?");
    window.addEventListener("beforeunload", warnOnClose);
    return () => {
      canLeave.current = null;
      window.removeEventListener("beforeunload", warnOnClose);
    };
  }, [hasDrafts, canLeave]);

  useEffect(() => {
    const saveBeforeLeaving = () => { void save(); };
    const visibilityChanged = () => { if (document.hidden) saveBeforeLeaving(); };
    window.addEventListener("pagehide", saveBeforeLeaving);
    document.addEventListener("visibilitychange", visibilityChanged);
    return () => {
      window.removeEventListener("pagehide", saveBeforeLeaving);
      document.removeEventListener("visibilitychange", visibilityChanged);
      cancelDebounce();
      if (Object.keys(pending.current).length) saveBeforeLeaving();
    };
  }, [cancelDebounce, save]);

  function edit(itemId: string, answer: string) {
    if (submittingRef.current || current.current.state !== "in_progress") return;
    const item = current.current.items.find(value => value.id === itemId);
    if (!item) return;
    const revised = { ...pending.current };
    revised[itemId] = {
      item_id: itemId,
      answer,
      expected_version: revised[itemId]?.expected_version ?? item.version,
    };
    pending.current = revised;
    setDrafts(revised);
    setError("");
    if (findConflict(current.current, revised)) return;
    setSaveStatus("waiting");
    cancelDebounce();
    debounce.current = window.setTimeout(() => { void save(); }, 450);
  }

  function resolveAnswer(itemId: string, keepLocal: boolean) {
    const saved = findConflict(current.current, pending.current);
    if (saved?.id !== itemId) return;
    const remaining = { ...pending.current };
    if (keepLocal) remaining[itemId] = { ...remaining[itemId], expected_version: saved.version };
    else delete remaining[itemId];
    pending.current = remaining;
    setDrafts(remaining);
    if (findConflict(current.current, remaining)) return;
    setSaveStatus(Object.keys(remaining).length ? "waiting" : "saved");
    setError("");
    void save();
  }

  async function submit() {
    if (submittingRef.current || current.current.state === "submitted" || isSessionClosed() || findConflict(current.current, pending.current)) return;
    submittingRef.current = true;
    setSubmitting(true);
    setError("");
    cancelDebounce();
    try {
      await saving.current;
      if (current.current.state !== "in_progress" || isSessionClosed() || findConflict(current.current, pending.current)) return;
      if (unconfirmed.current) await persistDraft(unconfirmed.current);
      if (isSessionClosed()) return;
      // 다른 기기의 변경을 놓치지 않도록 미응답을 포함한 모든 문항의 버전을 서버에서 일괄 검증
      const answers = current.current.items.map(item => pending.current[item.id]
        ?? { item_id: item.id, answer: item.answer, expected_version: item.version });
      const body = JSON.stringify(answers);
      // 응답 유실 후 같은 답안지를 재제출할 때는 기존 요청 ID 재사용
      if (submitRequest.current?.body !== body) {
        submitRequest.current = { body, id: levelTestRequestId() };
      }
      const result = await levelTestApi.submit(current.current.id, submitRequest.current.id, answers);
      applyRound(result);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) location.replace(loginUrl);
      setError(levelTestMessage(failure));
      if (failure instanceof ApiError && failure.status === 409) {
        try {
          await reconcileConflict();
        } catch {
          setSaveStatus("failed");
        }
      } else {
        setSaveStatus(Object.keys(pending.current).length ? "failed" : "saved");
      }
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  const conflict = saveStatus === "conflict" ? findConflict(round, drafts) : undefined;
  return { round, drafts, saveStatus, submitting, error, edit, save, submit, conflict,
    chooseServerAnswers: () => conflict && resolveAnswer(conflict.id, false),
    keepLocalAnswer: () => conflict && resolveAnswer(conflict.id, true) };
}
