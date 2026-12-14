import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { tutorApi } from "../api/tutorSession";
import type { Step } from "../api/solutionFlow";
import { photoHash, photoSteps } from "../utils/workPhoto";
import { ApiError } from "../auth";

const changed = "풀이 상태가 바뀌었어요. 최신 상태에서 다시 읽어 주세요.";

export type WorkPhotoReaderProps = {
  sessionId: number;
  revision: number;
  loginUrl: string;
  onReading: (reading: boolean) => void;
  onRead: (steps: Step[]) => void;
  onConflict: () => void;
};

export function useWorkPhotoRead({ sessionId, revision, loginUrl, onReading, onRead, onConflict }: WorkPhotoReaderProps) {
  const request = useRef<{ controller: AbortController; timer: number } | null>(null);
  // Keep only unedited transcriptions, never uploaded files or verdicts.
  const transcripts = useRef(new Map<string, Step[]>());
  const current = useRef({ sessionId, revision });
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [error, setError] = useState("");

  useLayoutEffect(() => { current.current = { sessionId, revision }; }, [sessionId, revision]);
  useEffect(() => () => {
    const active = request.current;
    if (!active) return;
    request.current = null;
    window.clearTimeout(active.timer);
    active.controller.abort();
    onReading(false);
  }, [onReading]);

  function cancel(message = "풀이 읽기를 중단했어요. 다시 읽거나 직접 입력할 수 있어요.") {
    const active = request.current;
    if (!active) return;
    request.current = null;
    window.clearTimeout(active.timer);
    active.controller.abort();
    setStartedAt(null);
    setError(message);
    onReading(false);
  }

  async function read(prepareFile: () => File | Promise<File>) {
    if (request.current) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => cancel("풀이 읽기 시간이 초과됐어요. 다시 읽거나 직접 입력해 주세요."), 135_000);
    request.current = { controller, timer };
    setStartedAt(performance.now());
    setError("");
    onReading(true);
    const isCurrent = () => sessionId === current.current.sessionId && revision === current.current.revision;
    try {
      const file = await prepareFile();
      const hash = await photoHash(file);
      if (controller.signal.aborted) return;
      if (!isCurrent()) throw new ApiError(409, changed);
      const cacheKey = hash && `${sessionId}:${hash}`;
      const saved = cacheKey && transcripts.current.get(cacheKey);
      if (saved) {
        onRead(saved.map(step => ({ ...step })));
        return;
      }
      const result = await tutorApi.workPhoto(sessionId, file, revision, controller.signal);
      if (controller.signal.aborted) return;
      if (!isCurrent() || (result.session_revision ?? revision) !== revision) throw new ApiError(409, changed);
      const steps = photoSteps(result, hash);
      if (cacheKey) {
        const cache = transcripts.current;
        if (cache.size >= 6) cache.delete(cache.keys().next().value!);
        cache.set(cacheKey, steps.map(step => ({ ...step })));
      }
      onRead(steps);
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) {
        location.replace(loginUrl);
        return;
      }
      if (failure instanceof ApiError && failure.status === 409 && sessionId === current.current.sessionId) onConflict();
      setError(failure instanceof ApiError && typeof failure.detail === "string"
        ? failure.detail : "풀이를 읽지 못했어요. 다시 시도하거나 직접 입력해 주세요.");
    } finally {
      if (request.current?.controller === controller) {
        request.current = null;
        window.clearTimeout(timer);
        setStartedAt(null);
        onReading(false);
      }
    }
  }

  return { read, cancel, startedAt, reading: startedAt !== null, error, setError };
}
