import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useSession } from '../auth/SessionProvider';
import { levelApi, levelError, type LevelOverview } from './api';

export function useLevelOverview() {
  const owner = useSession().profile?.user_id;
  const [state, setState] = useState<{ owner?: string; data?: LevelOverview; error?: string }>({});
  const [loading, setLoading] = useState(true);
  const sequence = useRef(0);
  const mounted = useRef<AbortSignal | null>(null);
  const load = useCallback(async (signal: AbortSignal) => {
    if (!owner || signal.aborted) return;
    const ticket = ++sequence.current;
    setLoading(true);
    try {
      const data = await levelApi.overview(signal);
      if (!signal.aborted && ticket === sequence.current) setState({ owner, data });
    } catch (error) {
      if (!signal.aborted && ticket === sequence.current) {
        setState(previous => ({ owner, data: previous.owner === owner ? previous.data : undefined, error: levelError(error) }));
      }
    } finally {
      if (!signal.aborted && ticket === sequence.current) setLoading(false);
    }
  }, [owner]);
  useFocusEffect(useCallback(() => {
    const controller = new AbortController();
    mounted.current = controller.signal;
    void load(controller.signal);
    const subscription = AppState.addEventListener('change', current => {
      if (current === 'active') void load(controller.signal);
    });
    return () => { controller.abort(); subscription.remove(); };
  }, [load]));

  function refresh() { if (mounted.current) void load(mounted.current); }
  return { data: state.owner === owner ? state.data : undefined, error: state.owner === owner ? state.error : undefined, loading, refresh };
}
