import { useEffect, useRef, useState } from "react";
import type { ChangeEvent } from "react";
import { OperationProgress } from "./OperationProgress";
import { useWorkPhotoRead } from "./useWorkPhotoRead";
import type { Step } from "../api/solutionFlow";

const supportedTypes = new Set(["image/jpeg", "image/png", "image/webp"]);
const accept = [...supportedTypes].join(",");

type Props = {
  sessionId: number;
  revision: number;
  loginUrl: string;
  disabled: boolean;
  reviewing: boolean;
  onConflict: () => void;
  onReading: (reading: boolean) => void;
  onRead: (steps: Step[]) => void;
};

export function TutorWorkPhoto({ sessionId, revision, loginUrl, disabled, reviewing, onReading, onRead, onConflict }: Props) {
  const picker = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const [photoUrl, setPhotoUrl] = useState("");
  const { read, reading, error, setError, cancel } = useWorkPhotoRead({
    sessionId, revision, loginUrl, onReading, onConflict, onRead,
  });
  useEffect(() => () => { if (photoUrl) URL.revokeObjectURL(photoUrl); }, [photoUrl]);

  async function select(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (!file || disabled || reviewing || reading) return;
    if (file.size > 30 * 1024 * 1024 || file.type && !supportedTypes.has(file.type)) {
      setError("30MB 이하의 JPEG·PNG·WebP 사진을 선택해 주세요.");
      return;
    }

    setPhotoUrl(URL.createObjectURL(file));
    await read(() => file);
  }

  const locked = disabled || reading || reviewing;
  return <div className="tutor-work-photo" role="group" aria-label="풀이 사진">
    <div className="tutor-actions">
      <button type="button" className="solution-button is-secondary" disabled={locked}
        onClick={() => picker.current?.click()}>풀이 사진 올리기</button>
      <button type="button" className="solution-button is-secondary" disabled={locked}
        onClick={() => camera.current?.click()}>풀이 사진 찍기</button>
    </div>
    <input ref={picker} type="file" accept={accept} aria-label="풀이 사진 파일 선택" hidden disabled={locked} onChange={(event) => void select(event)} />
    <input ref={camera} type="file" accept={accept} capture="environment" aria-label="풀이 사진 촬영" hidden disabled={locked} onChange={(event) => void select(event)} />
    {reading && <>
      <OperationProgress label="풀이 사진을 읽고 있어요" detail="인식이 끝나면 원본과 한 줄씩 비교할 수 있어요."/>
      <button type="button" className="q-text-button" onClick={() => cancel()}>읽기 중단</button>
    </>}
    {photoUrl && <details className="tutor-details" open={reading || reviewing || undefined}>
      <summary>올린 풀이 사진 보기</summary>
      <div className={reading ? "work-photo-scanning" : undefined}>
        <img className="tutor-source-photo tutor-work-photo-image" src={photoUrl} alt="확인할 손글씨 풀이 사진" />
      </div>
    </details>}
    {error && <p className="solution-error" role="alert">{error}</p>}
  </div>;
}
