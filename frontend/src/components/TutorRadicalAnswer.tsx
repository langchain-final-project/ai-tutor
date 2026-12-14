import { useEffect, useId, useRef, useState } from "react";
import type { MouseEvent } from "react";
import { coordinateNumber, pointInSvg, readDrawingPayload } from "../tutor-drawing";
import type { TutorAnswerProps, TutorDrawing } from "../tutor-drawing";
import { TutorText } from "./TutorText";

type Direction = "left" | "right";
type Draft = { origin: string; distance: string; direction: Direction | "" };
type Props = TutorAnswerProps & { drawing: TutorDrawing };

function readDraft(text: string): Draft {
  const payload = readDrawingPayload(text);
  if (payload?.kind !== "radical_position") return { origin: "", distance: "", direction: "" };
  return {
    origin: typeof payload.origin === "string" ? payload.origin : "",
    distance: typeof payload.distance === "string" ? payload.distance : "",
    direction: payload.direction === "left" || payload.direction === "right" ? payload.direction : "",
  };
}

function readDistance(text: string) {
  const compact = text.replace(/\s+/g, "").replace(/\\?sqrt|루트/g, "√");
  const radical = compact.match(/^(\d+)?√(?:\((\d+(?:\/\d+)?)\)|\{(\d+(?:\/\d+)?)\}|(\d+))(?:\/(\d+))?$/);
  if (!radical) return { value: coordinateNumber(compact), expression: compact };
  const argument = radical[2] ?? radical[3] ?? radical[4];
  const radicand = coordinateNumber(argument);
  const coefficient = Number(radical[1] ?? 1);
  const denominator = Number(radical[5] ?? 1);
  const value = radicand !== null && radicand > 0 && coefficient > 0 && denominator > 0
    ? coefficient * Math.sqrt(radicand) / denominator : null;
  // Explicit grouping keeps the full radicand in e.g. √12 and √(3/4).
  const expression = `${radical[1] ?? ""}sqrt(${argument})${radical[5] ? `/${radical[5]}` : ""}`;
  return { value, expression };
}

const LOW_X = 24;
const HIGH_X = 476;
const AXIS_Y = 66;

export function TutorRadicalAnswer({ drawing, text, disabled, feedback, wrong, onChange }: Props) {
  const [draft, setDraft] = useState(() => readDraft(text));
  const sent = useRef(text);
  const titleId = useId();
  const markName = drawing.labels?.[0] ?? "A";
  const { x_min: min, x_max: max } = drawing;
  const ticks = Array.from({ length: max - min + 1 }, (_, index) => min + index);
  const scaled = (x: number) => LOW_X + (x - min) / (max - min) * (HIGH_X - LOW_X);
  const origin = coordinateNumber(draft.origin);
  const { value: distance, expression } = readDistance(draft.distance);
  const target = origin !== null && distance !== null && distance > 0 && draft.direction
    ? origin + (draft.direction === "left" ? -distance : distance) : null;
  const inAxis = (value: number | null): value is number => value !== null && value >= min && value <= max;
  const sign = draft.direction === "left" ? "-" : "+";
  const offset = origin === 0 && sign === "+" ? "" : sign;
  const label = target === null ? null : `${origin === 0 ? "" : draft.origin}${offset}${expression}`;

  useEffect(() => {
    if (text !== sent.current) {
      sent.current = text;
      setDraft(readDraft(text));
    }
  }, [text]);

  function edit(next: Draft) {
    setDraft(next);
    const payload = Object.fromEntries(Object.entries(next).filter(([, value]) => value.trim()));
    const step = Object.keys(payload).length ? `@drawing ${JSON.stringify({ kind: "radical_position", ...payload })}` : "";
    sent.current = step;
    onChange(step);
  }

  function choose(event: MouseEvent<SVGSVGElement>) {
    if (disabled) return;
    const hit = pointInSvg(event);
    if (!hit || hit.x < LOW_X - 2 || hit.x > HIGH_X + 2 || Math.abs(hit.y - AXIS_Y) > 32) return;
    const value = Math.min(max, Math.max(min, min + (hit.x - LOW_X) / (HIGH_X - LOW_X) * (max - min)));
    if (!inAxis(origin)) edit({ ...draft, origin: String(Math.round(value)) });
    else if (Math.abs(hit.x - scaled(origin)) > 3) edit({ ...draft, direction: value < origin ? "left" : "right" });
  }

  return <fieldset className="tutor-drawing" disabled={disabled}>
    <legend>수직선에 무리수 표시하기</legend>
    <p className="solution-help">수직선에서 기준점을 고른 뒤, 이동하는 방향과 정확한 길이를 입력해 주세요.</p>
    <svg className="tutor-drawing-plot" data-editable={!disabled} viewBox="0 0 500 115" role="img"
      aria-labelledby={titleId} onClick={choose}>
      <title id={titleId}>{label === null ? "무리수를 표시할 수직선" : `수직선 위 점 ${markName}의 위치 ${label.replace("sqrt", "√")}`}</title>
      <rect className="tutor-drawing-field" x={LOW_X} y={AXIS_Y - 31} width={HIGH_X - LOW_X} height={62} rx={4} />
      <path className="tutor-drawing-axis" d={`M${LOW_X - 5} ${AXIS_Y}H${HIGH_X + 8}`} />
      <g className="tutor-drawing-ticks">
        {ticks.map(value => <g key={value}>
          <line x1={scaled(value)} y1={AXIS_Y - 5} x2={scaled(value)} y2={AXIS_Y + 5} />
          {(value % 2 === 0 || value === origin) && <text x={scaled(value)} y={AXIS_Y + 23} textAnchor="middle">{value}</text>}
        </g>)}
      </g>
      {inAxis(origin) && inAxis(target) && <path className="tutor-drawing-result" fill="none"
        d={`M${scaled(origin)} ${AXIS_Y} Q${(scaled(origin) + scaled(target)) / 2} ${AXIS_Y - 38} ${scaled(target)} ${AXIS_Y}`} />}
      <g className="tutor-drawing-point">
        {inAxis(origin) && <circle cx={scaled(origin)} cy={AXIS_Y} r={4} />}
        {inAxis(target) && <><circle cx={scaled(target)} cy={AXIS_Y} r={5} />
          <text x={scaled(target)} y={AXIS_Y - 27} textAnchor="middle">{markName}</text></>}
      </g>
    </svg>
    <div className="tutor-drawing-controls">
      <label className="solution-label">기준점 좌표<input className="solution-input" inputMode="numeric" maxLength={32}
        value={draft.origin} onChange={event => edit({ ...draft, origin: event.target.value })} /></label>
      <label className="solution-label">이동 방향<select className="solution-input" value={draft.direction}
        onChange={event => edit({ ...draft, direction: event.target.value as Draft["direction"] })}>
        <option value="">선택</option><option value="left">왼쪽</option><option value="right">오른쪽</option>
      </select></label>
      <label className="solution-label">옮기는 길이<input className="solution-input" placeholder="예: 2√3" maxLength={32}
        value={draft.distance} onChange={event => edit({ ...draft, distance: event.target.value })} /></label>
      <button type="button" className="solution-button is-secondary" aria-label="근호 입력"
        disabled={draft.distance.length >= 32} onClick={() => edit({ ...draft, distance: `${draft.distance}√` })}>√</button>
    </div>
    {label && <p className="solution-help">표시한 점 <TutorText text={`${markName} = ${label}`} inline />{!inAxis(target) && " · 수직선 범위를 벗어났어요."}</p>}
    {feedback && <div role="status" className={wrong ? "solution-help is-error" : "solution-help"}><TutorText text={feedback} generated /></div>}
    {text && <button type="button" className="solution-button is-quiet"
      onClick={() => edit({ origin: "", distance: "", direction: "" })}>표시 지우기</button>}
  </fieldset>;
}
