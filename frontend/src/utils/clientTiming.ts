import { useCallback, useLayoutEffect, useRef } from "react";

type Flow = "ocr" | "work-photo" | "submit" | "hint" | "more_help" | "answer";
type Stage = "upload" | "ocr" | "fetch" | "handwriting" | "prepare" | "turn" | "render";

// 개발 환경에서만 요청 본문·응답 내용·식별자를 제외한 시간 측정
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
    // 사진 품질 확인 대기 시간을 빼고 OCR 요청부터 측정 재개
    resume() { previous = performance.now(); },
    afterCommit() {
      // 첫 콜백은 화면 표시 전이므로 다음 프레임을 표시 완료 시점으로 추정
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

// 비동기 복구를 포함해 결과가 화면에 반영되는 시점에 맞춰 측정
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
