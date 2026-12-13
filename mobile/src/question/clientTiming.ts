import { useCallback, useLayoutEffect, useRef } from 'react';
import type { TutorIntent } from './types';

type Stage = 'upload' | 'ocr' | 'fetch' | 'handwriting' | 'prepare' | 'turn' | 'render';

// Same stage names and milliseconds as the web client. No learner data, images or IDs.
export function startTiming(flow: TutorIntent | 'ocr' | 'work-photo') {
  if (!__DEV__) return { step() {}, afterCommit() {} };
  let last = performance.now();
  const ms: Record<string, number> = {};
  let finished = false;
  function step(stage: Stage) {
    const now = performance.now();
    ms[stage] = Math.round(now - last);
    last = now;
  }
  return {
    step,
    afterCommit() {
      // Approximate the first frame after the result has been committed by React.
      let frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(() => {
          if (finished) return;
          finished = true;
          step('render');
          const result = { ...ms, total: Object.values(ms).reduce((sum, n) => sum + n, 0) };
          console.info(`[didgo.timing] ${JSON.stringify({ client: 'mobile', flow, ms: result })}`);
        });
      });
      return () => cancelAnimationFrame(frame);
    },
  };
}

export type ClientTiming = ReturnType<typeof startTiming>;

export function useDisplayTiming<T>(displayed: T) {
  const pending = useRef<{ expected: T; timing: ClientTiming } | null>(null);
  useLayoutEffect(() => {
    const match = pending.current;
    if (match && match.expected === displayed) return match.timing.afterCommit();
  }, [displayed]);
  return useCallback((expected: T, timing: ClientTiming) => {
    pending.current = { expected, timing };
  }, []);
}
