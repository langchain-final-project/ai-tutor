import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { ApiError } from '../api/client';
import { newId } from '../question/state';
import { levelApi, levelError, type LevelRound } from './api';

type Edit = { answer: string; version: number };
type SaveState = 'saved' | 'saving' | 'failed' | 'conflict';
const isConflict = (error: unknown) => error instanceof ApiError && error.status === 409;

export function useLevelRound(id: string) {
  const [round, setRound] = useState<LevelRound>();
  const [saveState, setSaveState] = useState<SaveState>('saved');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const snapshot = useRef<LevelRound | undefined>(undefined);
  const edits = useRef(new Map<string, Edit>());
  const unconfirmed = useRef(new Map<string, Edit>());
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saving = useRef<Promise<boolean> | null>(null);
  const live = useRef(true);
  const command = useRef(false);
  const conflict = useRef(false);
  const revision = useRef(0);
  const reads = useRef(0);
  const submitId = useRef<string | undefined>(undefined);
  const nextId = useRef<string | undefined>(undefined);

  const publish = useCallback((fresh: LevelRound) => {
    snapshot.current = fresh;
    if (fresh.state === 'submitted') {
      edits.current.clear();
      unconfirmed.current.clear();
    }
    if (live.current) setRound({ ...fresh, items: fresh.items.map(item => ({
      ...item, answer: edits.current.get(item.id)?.answer ?? item.answer,
    })) });
  }, []);

  const flush = useCallback((): Promise<boolean> => {
    if (timer.current) clearTimeout(timer.current);
    if (saving.current) return saving.current;
    if (conflict.current) return Promise.resolve(false);
    if (!edits.current.size) return Promise.resolve(true);
    if (live.current) setSaveState('saving');

    async function save() {
      while (edits.current.size) {
        const first = edits.current.entries().next().value;
        if (!first) break;
        const [itemId, latest] = first;
        // Replay the earlier write first if its response was lost. A later local
        // edit can then use the true server version rather than clobbering it.
        const edit = unconfirmed.current.get(itemId) ?? latest;
        try {
          const fresh = await levelApi.save(id, { item_id: itemId, answer: edit.answer, expected_version: edit.version });
          unconfirmed.current.delete(itemId);
          const newer = edits.current.get(itemId);
          const saved = fresh.items.find(item => item.id === itemId);
          if (newer === edit) edits.current.delete(itemId);
          else if (newer && saved) edits.current.set(itemId, { ...newer, version: saved.version });
          publish(fresh);
        } catch (failure) {
          if (isConflict(failure)) {
            try {
              const fresh = await levelApi.get(id);
              const saved = fresh.items.find(item => item.id === itemId);
              unconfirmed.current.delete(itemId);
              if (fresh.state === 'submitted' || saved?.answer === edits.current.get(itemId)?.answer) {
                edits.current.delete(itemId);
                publish(fresh);
                continue;
              }
              publish(fresh);
              conflict.current = true;
              if (live.current) setSaveState('conflict');
              return false;
            } catch { /* Keep the typed answer for a retry. */ }
          }
          unconfirmed.current.set(itemId, edit);
          if (live.current) setSaveState('failed');
          return false;
        }
      }
      if (live.current) setSaveState('saved');
      return true;
    }

    const task = save().finally(() => { saving.current = null; });
    saving.current = task;
    return task;
  }, [id, publish]);

  const load = useCallback(async (signal?: AbortSignal) => {
    const requestedRevision = revision.current;
    const ticket = ++reads.current;
    try {
      const fresh = await levelApi.get(id, signal);
      if (!signal?.aborted && ticket === reads.current && requestedRevision === revision.current
        && !edits.current.size && !saving.current && !command.current) {
        publish(fresh);
        if (live.current) setError('');
      }
    } catch (failure) {
      if (!signal?.aborted && ticket === reads.current && live.current && !snapshot.current) setError(levelError(failure));
    }
  }, [id, publish]);

  useEffect(() => {
    live.current = true;
    return () => { live.current = false; void flush(); };
  }, [flush]);

  useFocusEffect(useCallback(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const subscription = AppState.addEventListener('change', status => {
      if (status !== 'active' || edits.current.size) void flush();
      else void load(controller.signal);
    });
    return () => { controller.abort(); subscription.remove(); void flush(); };
  }, [flush, load]));

  function edit(itemId: string, answer: string) {
    const current = snapshot.current;
    const item = current?.items.find(entry => entry.id === itemId);
    if (!item || current?.state !== 'in_progress' || command.current) return;
    revision.current += 1;
    edits.current.set(itemId, { answer, version: edits.current.get(itemId)?.version ?? item.version });
    publish(current);
    if (conflict.current) return;
    setSaveState('saving');
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => { void flush(); }, 350);
  }

  function restore() {
    const current = snapshot.current;
    if (!current) return;
    for (const [itemId, edit] of edits.current) {
      if (current.items.find(item => item.id === itemId)?.version !== edit.version) {
        edits.current.delete(itemId);
        unconfirmed.current.delete(itemId);
      }
    }
    conflict.current = false;
    setSaveState('saved');
    publish(current);
    void flush();
  }

  async function submit() {
    if (command.current) return;
    revision.current += 1;
    command.current = true;
    setBusy(true);
    setError('');
    try {
      if (!(await flush()) || snapshot.current?.state !== 'in_progress') return;
      const answers = snapshot.current.items.map(item => ({ item_id: item.id, answer: item.answer, expected_version: item.version }));
      submitId.current ??= newId();
      publish(await levelApi.submit(id, submitId.current, answers));
    } catch (failure) {
      if (isConflict(failure)) {
        try { publish(await levelApi.get(id)); } catch { /* The student can retry. */ }
        submitId.current = undefined;
      }
      if (live.current && snapshot.current?.state !== 'submitted') setError(levelError(failure));
    } finally { command.current = false; if (live.current) setBusy(false); }
  }

  async function next() {
    if (command.current) return undefined;
    command.current = true;
    setBusy(true);
    setError('');
    try {
      nextId.current ??= newId();
      return await levelApi.next(id, nextId.current);
    } catch (failure) {
      if (live.current) setError(levelError(failure));
      return undefined;
    } finally { command.current = false; if (live.current) setBusy(false); }
  }

  return { round, saveState, error, busy, edit, flush, restore, submit, next, reload: () => { setError(''); void load(); } };
}
