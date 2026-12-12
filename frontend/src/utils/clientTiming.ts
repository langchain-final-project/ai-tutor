import { useCallback, useLayoutEffect, useRef } from "react";

type Flow = "ocr" | "work-photo" | "submit" | "hint" | "more_help" | "answer";
type Stage = "upload" | "ocr" | "fetch" | "handwriting" | "prepare" | "turn" | "render";

// Local development measurements only. Never include API bodies, response text or identifiers.
export function startTiming(flow: Flow, report?: (ms: Record<string, number>) => void) {
  if (!import.meta.env?.DEV && !report) return { step() {}, resume() {}, afterCommit() {} };
  let previous = performance.now();
  const ms: Record<string, number> = {};
  let finished = false;
  function step(stage: Stage) {
    const now = performance.now();
    ms[stage] = Math.round(now - previous);
    previous = now;
  }
  return {
    step,
    // Pause during manual photo quality confirmation, then resume at the OCR request.
    resume() { previous = performance.now(); },
    afterCommit() {
      // The first frame callback runs before paint. The next one approximates its completion.
      let frame = requestAnimationFrame(() => {
        frame = requestAnimationFrame(() => {
          if (finished) return;
          finished = true;
          step("render");
          const result = { ...ms, total: Object.values(ms).reduce((sum, n) => sum + n, 0) };
          if (report) report(result);
          else if (import.meta.env?.DEV) console.info(`[didgo.timing] ${JSON.stringify({ client: "web", flow, ms: result })}`);
        });
      });
      return () => cancelAnimationFrame(frame);
    },
  };
}

export type ClientTiming = ReturnType<typeof startTiming>;

// Bind timing to the React update that contains the result, including asynchronous recovery.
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
