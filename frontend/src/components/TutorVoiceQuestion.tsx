import { useEffect, useRef, useState } from "react";
import { ApiError } from "../auth";
import { tutorApi } from "../api/tutorSession";
import { VoiceQuestionRecorder } from "../voice-question";
import type { VoiceState } from "../voice-question";

type Props = { sessionId: number; disabled: boolean; onBusy: (busy: boolean) => void; onQuestion: (text: string) => Promise<boolean> };

export function TutorVoiceQuestion({ sessionId, disabled, onBusy, onQuestion }: Props) {
  const [state, setState] = useState<VoiceState>({ phase: "idle", message: "" });
  const recorder = useRef<VoiceQuestionRecorder | null>(null);
  const callbacks = useRef({ onBusy, onQuestion });
  callbacks.current = { onBusy, onQuestion };
  useEffect(() => {
    const recording = new VoiceQuestionRecorder({
      acquire: async () => {
        if (!window.isSecureContext) throw new Error("마이크를 사용하려면 HTTPS 주소로 접속해 주세요. 노트북에서는 localhost도 사용할 수 있어요.");
        if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
          throw new Error("이 브라우저에서는 녹음을 지원하지 않아요. 최신 삼성 인터넷이나 Chrome으로 열어 주세요.");
        return navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true }, video: false });
      },
      recorder: stream => {
        const mimeType = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"]
          .find(type => MediaRecorder.isTypeSupported(type));
        return new MediaRecorder(stream, { ...(mimeType && { mimeType }), audioBitsPerSecond: 32000 });
      },
      transcribe: async (audio, signal) => {
        try { return (await tutorApi.voiceQuestion(sessionId, audio, signal)).text; }
        catch (error) {
          if (error instanceof ApiError) throw new Error(typeof error.detail === "string" ? error.detail : "음성 질문을 인식하지 못했어요. 로그인과 연결 상태를 확인해 주세요.");
          if (error instanceof TypeError) throw new Error("음성 질문을 보내지 못했어요. 연결 상태를 확인해 주세요.");
          throw error;
        }
      },
      deliver: text => callbacks.current.onQuestion(text),
      onState: value => { setState(value); callbacks.current.onBusy(value.phase !== "idle"); },
    });
    recorder.current = recording;
    setState({ phase: "idle", message: "" });
    return () => { recording.dispose(); recorder.current = null; callbacks.current.onBusy(false); };
  }, [sessionId]);
  useEffect(() => {
    // A background session/state change must not send stale audio. During
    // sending, the ordinary tutor request owns cancellation and retries.
    if (disabled && recorder.current && ["permission", "recording", "transcribing"].includes(recorder.current.state.phase))
      recorder.current.cancel();
  }, [disabled]);
  useEffect(() => {
    const visibility = () => { if (document.hidden) recorder.current?.cancel(); };
    document.addEventListener('visibilitychange', visibility);
    return () => document.removeEventListener('visibilitychange', visibility);
  }, []);
  const { phase, message } = state;
  useEffect(() => {
    if (!state.transient) return;
    const timeout = window.setTimeout(() => setState({phase: "idle", message: ""}), 3000);
    return () => window.clearTimeout(timeout);
  }, [state]);
  return <div className="tutor-voice-question">
    <div className="q-actions">
      {phase === "idle" ? <button type="button" className="q-button is-outline" disabled={disabled} onClick={() => void recorder.current?.start()}>
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8"><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></svg> 음성으로 질문
      </button> : phase === "recording" ? <button type="button" className="q-button tutor-voice-stop" onClick={() => recorder.current?.stop()}>녹음 끝내고 보내기</button> : null}
      {["permission", "recording", "transcribing"].includes(phase) && <button type="button" className="q-text-button" onClick={() => recorder.current?.cancel()}>취소</button>}
    </div>
    {message && <p className="q-caption" role="status">{message}</p>}
  </div>;
}
