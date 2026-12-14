import { useCallback, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
import { questionMessage } from '../question/api';
import { learningRecordsApi } from './client';
import type { LearningRecords } from './api';

type Result = {
  owner?: string;
  data?: LearningRecords;
  error?: string;
  count?: number;
  loading?: boolean;
};

// Never show a partial page as a complete learning summary. Keep the last
// successful result visible while refreshing, scoped to the signed-in owner.
export function useRecords(view: 'home'|'summary' = 'summary') {
  const owner = useSession().profile?.user_id;
  const [result, setResult] = useState<Result>({});
  const [now, setNow] = useState(() => Date.now());
  const focus = useRef<AbortController | null>(null);
  const inFlight = useRef<AbortSignal | null>(null);
  const refresh = useCallback(async () => {
    const signal = focus.current?.signal;
    if (!owner || !signal || signal.aborted || inFlight.current === signal) return;
    inFlight.current = signal;
    const active = () => !signal.aborted && focus.current?.signal === signal;
    setResult(old => ({ owner, data: old.owner === owner ? old.data : undefined, loading: true }));
    try {
      const data = await learningRecordsApi.list(signal, count => {
        if (active()) setResult(old => ({ ...old, count }));
      }, view);
      if (active()) {
        setResult({ owner, data });
        setNow(Date.now());
      }
    } catch (e) {
      if (active()) setResult(old => ({
        owner, data: old.owner === owner ? old.data : undefined, error: questionMessage(e),
      }));
    } finally {
      if (inFlight.current === signal) inFlight.current = null;
    }
  }, [owner,view]);

  useFocusEffect(useCallback(() => {
    const c = new AbortController();
    focus.current = c;
    void refresh();
    const sub = AppState.addEventListener('change', state => {
      if (state === 'active') void refresh();
    });
    return () => {
      c.abort();
      sub.remove();
      if (focus.current === c) focus.current = null;
    };
  }, [refresh]));

  const current = result.owner === owner ? result : {};
  const progress = current.count
    ? `풀이 ${current.count}건을 읽었어요. 나머지 학습 기록을 불러오고 있어요…`
    : '학습 기록을 불러오고 있어요…';
  return { now, data: current.data, error: current.error, refreshing: !!current.loading, refresh, progress };
}
