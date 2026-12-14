import AsyncStorage from '@react-native-async-storage/async-storage';
import * as ImagePicker from 'expo-image-picker';
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { draftOrigin } from '../api';
import { useSession } from '../auth/SessionProvider';
import { emptyDraft, parseDraft, type QuestionDraft } from './state';
import { readSessionDraft, saveQuestionDraft } from './draft-storage';
import { recoverProblemPhoto } from './photo-recovery';

type Store = { draft: QuestionDraft; hydrated: boolean; storageError: string; read(): QuestionDraft; restoreSession(id: number): Promise<QuestionDraft | null>; commit(update: Partial<QuestionDraft>): Promise<void>; flush(): Promise<void> };
const Context = createContext<Store | null>(null);
export function useQuestionDraft() { const c = useContext(Context); if (!c) throw new Error('QuestionProvider required'); return c; }
export function QuestionProvider({ children }: { children: ReactNode }) {
  const { profile } = useSession();
  const storageKey = `didgo.question.v1:${draftOrigin}:${profile?.user_id ?? 'signed-out'}`;
  return <ScopedStore key={storageKey} storageKey={storageKey} signedIn={!!profile}>{children}</ScopedStore>;
}
function ScopedStore({ children, storageKey, signedIn }: { children: ReactNode; storageKey: string; signedIn: boolean }) {
  const [draft, setDraft] = useState<QuestionDraft>(emptyDraft); const current = useRef(draft);
  const [hydrated, setHydrated] = useState(false); const [storageError, setStorageError] = useState('');
  const queue = useRef<Promise<void>>(Promise.resolve());
  const restoring = useRef<Promise<QuestionDraft> | null>(null);
  const read = useCallback(() => current.current, []);
  const flush = useCallback(async () => {
    await restoring.current?.catch(() => {});
    let last: Promise<void>;
    do {
      last = queue.current;
      await last.catch(() => {});
    } while (queue.current !== last);
    await last;
  }, []);
  const restoreSession = useCallback(async (id: number) => { await queue.current.catch(() => {}); return readSessionDraft(AsyncStorage, storageKey, id); }, [storageKey]);
  useEffect(() => {
    let alive = true;
    // Reuse the native result when development Strict Mode mounts the effect twice.
    const task = restoring.current ??= (signedIn ? AsyncStorage.getItem(storageKey) : Promise.resolve(null)).then(async raw => {
      const saved = parseDraft(raw);
      const value = signedIn ? await recoverProblemPhoto(saved, ImagePicker.getPendingResultAsync) : saved;
      if (value !== saved) await saveQuestionDraft(AsyncStorage, storageKey, value);
      return value;
    });
    task.then(value => {
      if (alive) { current.current = value; setDraft(value); setHydrated(true); }
    }).catch(() => { if (alive) { setHydrated(true); setStorageError('작성 중인 내용을 불러오지 못했어요.'); } });
    return () => { alive = false; };
  }, [signedIn, storageKey]);
  const commit = useCallback(async (update: Partial<QuestionDraft>) => {
    const value = { ...current.current, ...update }; current.current = value; setDraft(value);
    if (!signedIn) return;
    const task = queue.current.catch(() => {}).then(() => saveQuestionDraft(AsyncStorage, storageKey, value));
    queue.current = task;
    try { await task; setStorageError(''); }
    catch { setStorageError('작성 내용을 기기에 저장하지 못했어요. 저장 공간을 확인해 주세요.'); throw new Error('작성 내용을 저장하지 못해 요청을 보내지 않았어요. 다시 시도해 주세요.'); }
  }, [signedIn, storageKey]);
  return <Context.Provider value={{ draft, hydrated, storageError, commit, read, restoreSession, flush }}>{children}</Context.Provider>;
}
