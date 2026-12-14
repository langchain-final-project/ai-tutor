import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./auth";
import { levelTestApi, levelTestMessage, levelTestRequestId, type LevelTestDraft, type LevelTestRound } from "./level-test-api";

type SaveStatus = "saved" | "waiting" | "saving" | "failed" | "conflict";
type Drafts = Record<string, LevelTestDraft>;

export function useLevelTestRound(initialRound: LevelTestRound, loginUrl: string) {
  const [round, setRound] = useState(initialRound);
  const [drafts, setDrafts] = useState<Drafts>({});
  const [saveStatus, setSaveStatus] = useState<SaveStatus>("saved");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const current = useRef(round);
  const pending = useRef(drafts);
  const unconfirmed = useRef<LevelTestDraft | null>(null);
  const saving = useRef<Promise<boolean> | null>(null);
  const debounce = useRef<number | null>(null);
  const submittingRef = useRef(false);
  const conflicts = useRef(new Set<string>());
  const submitRequest = useRef<{ body: string; id: string } | null>(null);

  const applyRound = useCallback((next: LevelTestRound) => {
    current.current = next;
    setRound(next);
    if (next.state === "submitted") {
      pending.current = {};
      unconfirmed.current = null;
      conflicts.current.clear();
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
    conflicts.current.clear();
    for (const item of latest.items) {
      const seen = current.current.items.find(previous => previous.id === item.id);
      if (!seen) continue;
      const draft = remaining[item.id] ?? { item_id: item.id, answer: seen.answer, expected_version: seen.version };
      if (draft.answer === item.answer) delete remaining[item.id];
      else if (draft.expected_version !== item.version) {
        remaining[item.id] = draft;
        conflicts.current.add(item.id);
      }
    }
    pending.current = remaining;
    setDrafts(remaining);
    applyRound(latest);
    setSaveStatus(conflicts.current.size ? "conflict" : Object.keys(remaining).length ? "waiting" : "saved");
  }, [applyRound]);

  const persistDraft = useCallback(async (draft: LevelTestDraft) => {
    // If the response is lost, replay this exact write before sending a newer edit.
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
    // A PATCH acknowledges only this edit. Adopting unrelated remote answers
    // would silently change the sheet the student is reviewing for submission.
    applyRound({ ...next, items: current.current.items.map(item => item.id === saved?.id ? saved : item) });
  }, [applyRound]);

  const save = useCallback((): Promise<boolean> => {
    cancelDebounce();
    if (saving.current) return saving.current;
    if (submittingRef.current || current.current.state === "submitted") return Promise.resolve(true);
    if (conflicts.current.size) return Promise.resolve(false);
    if (!Object.keys(pending.current).length) return Promise.resolve(true);

    const run = (async () => {
      setSaveStatus("saving");
      setError("");
      try {
        let draft = unconfirmed.current ?? Object.values(pending.current)[0];
        while (draft && !submittingRef.current) {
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
    if (conflicts.current.size) return;
    setSaveStatus("waiting");
    cancelDebounce();
    debounce.current = window.setTimeout(() => { void save(); }, 450);
  }

  function resolveAnswer(itemId: string, keepLocal: boolean) {
    const saved = current.current.items.find(item => item.id === itemId);
    if (!saved || !conflicts.current.has(itemId)) return;
    const remaining = { ...pending.current };
    if (keepLocal) remaining[itemId] = { ...remaining[itemId], expected_version: saved.version };
    else delete remaining[itemId];
    conflicts.current.delete(itemId);
    pending.current = remaining;
    setDrafts(remaining);
    if (conflicts.current.size) return;
    setSaveStatus(Object.keys(remaining).length ? "waiting" : "saved");
    setError("");
    void save();
  }

  async function submit() {
    if (submittingRef.current || conflicts.current.size || current.current.state === "submitted") return;
    submittingRef.current = true;
    setSubmitting(true);
    setError("");
    cancelDebounce();
    try {
      await saving.current;
      if (conflicts.current.size || current.current.state !== "in_progress") return;
      if (unconfirmed.current) await persistDraft(unconfirmed.current);
      // Include saved and unanswered items too. The server checks every version
      // atomically, so another device cannot fill a blank behind this screen.
      const answers = current.current.items.map(item => pending.current[item.id]
        ?? { item_id: item.id, answer: item.answer, expected_version: item.version });
      const body = JSON.stringify(answers);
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
      }
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  const conflict = saveStatus === "conflict"
    ? round.items.find(item => drafts[item.id] && drafts[item.id].expected_version !== item.version)
    : undefined;
  return { round, drafts, saveStatus, submitting, error, edit, save, submit, conflict,
    chooseServerAnswers: () => conflict && resolveAnswer(conflict.id, false),
    keepLocalAnswer: () => conflict && resolveAnswer(conflict.id, true) };
}
