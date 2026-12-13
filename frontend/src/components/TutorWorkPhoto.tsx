import { useEffect, useRef, useState } from "react";
import type { ChangeEvent } from "react";
import { useWorkPhotoRead, type WorkPhotoReaderProps } from "./useWorkPhotoRead";
import { startTiming, useDisplayTiming, type ClientTiming } from "../utils/clientTiming";

const supportedTypes = new Set(["image/jpeg", "image/png", "image/webp"]);
const accept = [...supportedTypes].join(",");

type Props = WorkPhotoReaderProps & {
  disabled: boolean;
  reviewing: boolean;
  onDirectEntry: () => void;
};

export function TutorWorkPhoto({ disabled, reviewing, onRead, onDirectEntry, ...reader }: Props) {
  const picker = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [photoUrl, setPhotoUrl] = useState("");
  const [elapsed, setElapsed] = useState(0);
  const [recognition, setRecognition] = useState<number | null>(null);
  const readingTime = useRef<ClientTiming | null>(null);
  const measurePhoto = useDisplayTiming(reviewing);
  const { read, cancel, reading, startedAt, error, setError } = useWorkPhotoRead({
    ...reader,
    onRead: (result, revision) => {
      if (readingTime.current) {
        readingTime.current.step("handwriting");
        measurePhoto(true, readingTime.current);
      }
      setRecognition(result.recognition_seconds);
      onRead(result, revision);
    },
  });
  const locked = disabled || reading || reviewing;

  useEffect(() => () => { if (photoUrl) URL.revokeObjectURL(photoUrl); }, [photoUrl]);
  useEffect(() => {
    if (startedAt === null) return;
    const timer = window.setInterval(() => setElapsed((performance.now() - startedAt) / 1000), 100);
    return () => window.clearInterval(timer);
  }, [startedAt]);

  function select(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (!selected || locked) return;
    if (selected.size > 30 * 1024 * 1024 || selected.type && !supportedTypes.has(selected.type)) {
      setError("30MB 이하의 JPEG·PNG·WebP 사진을 선택해 주세요.");
      return;
    }
    setFile(selected);
    setPhotoUrl(URL.createObjectURL(selected));
    void recognize(selected);
  }

  async function recognize(photo: File) {
    const started = performance.now();
    readingTime.current = startTiming("work-photo");
    setElapsed(0);
    setRecognition(null);
    await read(() => photo);
    setElapsed((performance.now() - started) / 1000);
  }

  return <div className="tutor-work-photo" role="group" aria-label="풀이 사진">
    <div className="tutor-actions">
      <button type="button" className="solution-button is-secondary" disabled={locked}
        onClick={() => picker.current?.click()}>풀이 사진 올리기</button>
      <button type="button" className="solution-button is-secondary" disabled={locked}
        onClick={() => camera.current?.click()}>풀이 사진 찍기</button>
      {reading && <button type="button" className="solution-button is-secondary" onClick={() => cancel()}>읽기 중단</button>}
      {!locked && file && <button type="button" className="solution-button is-secondary" onClick={() => void recognize(file)}>같은 사진 다시 읽기</button>}
      {!reviewing && <button type="button" className="solution-button is-secondary" onClick={() => { cancel(); onDirectEntry(); }}>직접 입력하기</button>}
    </div>
    <input ref={picker} type="file" accept={accept} aria-label="풀이 사진 파일 선택" hidden disabled={locked} onChange={(event) => void select(event)} />
    <input ref={camera} type="file" accept={accept} capture="environment" aria-label="풀이 사진 촬영" hidden disabled={locked} onChange={(event) => void select(event)} />
    {photoUrl && <details className="tutor-details" open={reviewing || undefined}>
      <summary>올린 풀이 사진 보기</summary>
      <img className="tutor-source-photo tutor-work-photo-image" src={photoUrl} alt="확인할 손글씨 풀이 사진" />
    </details>}
    {photoUrl && <p className="solution-help tutor-timing">
      {reading ? "풀이 사진을 읽는 중 · " : ""}읽기 요청 후 {elapsed.toFixed(1)}초
      {recognition !== null && ` · 서버 인식 ${recognition.toFixed(1)}초`}
    </p>}
    {reading && <p className="solution-help" role="status">사진에 쓴 풀이를 줄별로 읽고 있어요.</p>}
    {error && <p className="solution-error" role="alert">{error}</p>}
  </div>;
}
