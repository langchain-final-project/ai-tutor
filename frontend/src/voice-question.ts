// Recording lifecycle is separate from React so late permission/transcription
// responses cannot send a question after cancellation or a session change.
export type VoicePhase = "idle" | "permission" | "recording" | "transcribing" | "sending";
export type VoiceState = { phase: VoicePhase; message: string; transient?: boolean };
export const MAX_VOICE_BYTES = 2 * 1024 * 1024;
export const MAX_VOICE_MS = 60_000;
type Options = {
  acquire: () => Promise<MediaStream>;
  recorder: (stream: MediaStream) => MediaRecorder;
  transcribe: (audio: Blob, signal: AbortSignal) => Promise<string>;
  deliver: (text: string) => Promise<boolean>;
  onState: (state: VoiceState) => void;
  maxMs?: number;
};

export function voiceError(error: unknown): string {
  if (error instanceof Error) {
    if (error.name === "NotAllowedError" || error.name === "SecurityError")
      return "마이크 사용을 허용해 주세요. 태블릿에서는 HTTPS 주소로 접속해 주세요.";
    if (error.name === "NotFoundError") return "사용할 수 있는 마이크를 찾지 못했어요.";
    if (error.name === "NotReadableError") return "다른 앱에서 마이크를 사용 중인지 확인해 주세요.";
    return error.message;
  }
  return "음성 질문을 처리하지 못했어요. 질문을 직접 입력할 수 있어요.";
}

export class VoiceQuestionRecorder {
  private options: Options;
  private generation = 0;
  private disposed = false;
  private stream: MediaStream | null = null;
  private recorder: MediaRecorder | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private aborter: AbortController | null = null;
  state: VoiceState = { phase: "idle", message: "" };

  constructor(options: Options) { this.options = options; }

  private update(phase: VoicePhase, message: string, transient = false) {
    this.state = transient ? { phase, message, transient } : { phase, message };
    if (!this.disposed) this.options.onState(this.state);
  }

  private release() {
    clearTimeout(this.timer);
    this.timer = undefined;
    this.stream?.getTracks().forEach(track => track.stop());
    this.stream = null;
    this.recorder = null;
  }

  private fail(error: unknown) {
    this.cancel(false);
    this.update("idle", voiceError(error));
  }

  async start() {
    if (this.disposed || this.state.phase !== "idle") return;
    const generation = ++this.generation;
    this.aborter = new AbortController();
    this.update("permission", "마이크 사용 권한을 확인하고 있어요…");
    try {
      const stream = await this.options.acquire();
      if (generation !== this.generation || this.disposed) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      this.stream = stream;
      const recorder = this.options.recorder(stream);
      this.recorder = recorder;
      const chunks: Blob[] = [];
      let bytes = 0;
      let finished = false;
      recorder.ondataavailable = event => {
        if (generation !== this.generation || !event.data.size) return;
        bytes += event.data.size;
        if (bytes > MAX_VOICE_BYTES) { this.fail(new Error("녹음이 너무 커요. 질문을 짧게 나누어 말해 주세요.")); return; }
        chunks.push(event.data);
      };
      recorder.onerror = () => {
        if (generation === this.generation) this.fail(new Error("녹음을 마치지 못했어요. 마이크를 확인해 주세요."));
      };
      recorder.onstop = () => {
        if (finished || generation !== this.generation) return;
        finished = true;
        const audio = new Blob(chunks, { type: recorder.mimeType || chunks[0]?.type || "audio/webm" });
        this.release();
        void this.finish(audio, generation);
      };
      recorder.start(250);
      this.update("recording", "최대 1분 동안 녹음해요. 녹음을 마치면 질문을 글자로 바꿔 풀이와 함께 보내요.");
      this.timer = setTimeout(() => this.stop(), this.options.maxMs ?? MAX_VOICE_MS);
    } catch (error) {
      if (generation === this.generation) this.fail(error);
    }
  }

  stop() {
    if (this.state.phase !== "recording" || !this.recorder) return;
    clearTimeout(this.timer);
    this.update("transcribing", "말한 질문을 글자로 바꾸고 있어요…");
    try { if (this.recorder.state !== "inactive") this.recorder.stop(); }
    catch (error) { this.fail(error); }
  }

  private async finish(audio: Blob, generation: number) {
    try {
      if (!audio.size) throw new Error("녹음된 소리가 없어요. 다시 말해 주세요.");
      this.update("transcribing", "말한 질문을 글자로 바꾸고 있어요…");
      const signal = this.aborter!.signal;
      const text = (await this.options.transcribe(audio, signal)).trim();
      if (this.disposed || generation !== this.generation || signal.aborted) return;
      if (!text || text.length > 2000) throw new Error("질문을 확인하지 못했어요. 짧게 나누어 다시 말해 주세요.");
      this.update("sending", "현재 문제와 풀이를 함께 보내고 있어요…");
      const sent = await this.options.deliver(text);
      if (generation === this.generation && !this.disposed)
        this.update("idle", sent ? "음성 질문을 보냈어요." : "인식된 질문은 입력 칸에 남겼어요. 풀이와 저장 상태를 확인한 뒤 질문을 보내 주세요.", sent);
    } catch (error) {
      if (generation === this.generation && !this.disposed) this.fail(error);
    }
  }

  cancel(announce = true) {
    ++this.generation;
    this.aborter?.abort();
    this.aborter = null;
    const recorder = this.recorder;
    this.release();
    try { if (recorder && recorder.state !== "inactive") recorder.stop(); } catch { /* already stopped */ }
    if (announce) this.update("idle", "음성 질문을 취소했어요.", true);
  }

  dispose() { this.disposed = true; this.cancel(false); }
}
