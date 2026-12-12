import { useEffect, useRef, useState } from "react";
import { requestVisualHelp } from "../api/problemOcr";
import type { VisualHelpMode } from "../api/problemOcr";
import { tutorApi } from "../api/tutorSession";
import type { TutorTargetChoice } from "../api/tutorSession";
import { TutorText } from "./TutorText";

type Props = {
  submissionId: number;
  version: number | null;
  confirmed: boolean;
  disabled: boolean;
  wholeOriginal: boolean;
};

export function PhotoVisualHelp({ submissionId, version, confirmed, disabled, wholeOriginal }: Props) {
  const [choices, setChoices] = useState<TutorTargetChoice[]>([]);
  const [choiceId, setChoiceId] = useState("");
  const [result, setResult] = useState<{ message: string; mode: VisualHelpMode } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);

  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    if (!confirmed || version === null) return;
    const controller = new AbortController();
    void tutorApi.targets(submissionId, controller.signal).then(value => {
      if (!controller.signal.aborted && value.input_version_number === version) setChoices(value.choices);
    }).catch(() => { /* The full photo remains available if target selection cannot load. */ });
    return () => controller.abort();
  }, [confirmed, submissionId, version]);

  async function ask(mode: VisualHelpMode) {
    if (disabled || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const response = await requestVisualHelp(submissionId, version, choiceId || null, mode, controller.signal);
      if (!controller.signal.aborted) setResult(response);
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "사진 풀이를 불러오지 못했어요.");
    } finally {
      if (active.current === controller) active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return <section className="review-section photo-visual-help" aria-label="사진으로 풀이 도움" aria-busy={busy}>
    <h3>사진으로 풀이 도움</h3>
    <p className="review-help">
      {wholeOriginal ? "사진 인식이 끝나지 않아 저장한 원본 전체를 사용할 수 있어요." : "사진에서 AI가 읽은 내용을 바탕으로 도움을 받아요."}
    </p>
    {choices.length > 0 && <label>도움받을 소문항
      <select value={choiceId} disabled={disabled || busy} onChange={event => {
        setChoiceId(event.target.value);
        setResult(null);
        setError("");
      }}>
        <option value="">사진 전체</option>
        {choices.map(choice => <option key={choice.id} value={choice.id}>{choice.label}</option>)}
      </select>
    </label>}
    <div className="review-region-actions">
      <button type="button" disabled={disabled || busy} onClick={() => void ask("hint")}>사진으로 첫 힌트</button>
      <button type="button" disabled={disabled || busy} onClick={() => void ask("explain")}>사진 참고 풀이 보기</button>
    </div>
    {busy && <p className="review-help" role="status">모델에 사진을 보내 풀이를 확인하고 있어요…</p>}
    {error && <p className="review-error" role="alert">{error}</p>}
    {!disabled && result && <div aria-live="polite">
      <h4>{result.mode === "hint" ? "AI 참고 힌트" : "AI 참고 풀이"}</h4>
      <div className="photo-visual-help-result"><TutorText text={result.message} generated /></div>
    </div>}
  </section>;
}
