import { useEffect, useId, useRef, useState } from "react";
import { readDrawingPayload } from "../tutor-drawing";
import type { TutorAnswerProps } from "../tutor-drawing";
import {
  constructionSides, constructionState, readConstructionActions, serializeConstruction, sideVertices,
} from "../construction-drawing";
import type { ConstructionAction, ConstructionOptions, Intersection, Side, Vertex } from "../construction-drawing";
import { TutorText } from "./TutorText";

type Props = TutorAnswerProps & { drawing: { construction: ConstructionOptions } };

const intersectionNames = { upper: "위쪽 교점", lower: "아래쪽 교점" } as const;

function ConstructionPlot({ state, options, disabled, onPick }: {
  state: ReturnType<typeof constructionState>;
  options: ConstructionOptions;
  disabled: boolean;
  onPick: (side: Intersection) => void;
}) {
  const title = useId();
  const width = 440, height = 290, margin = 15;
  const base = state?.base ?? 0;
  const candidates = Object.entries(state?.points ?? {}) as [Intersection, { x: number; y: number }][];
  const reach = Math.max(1, ...Object.values(options.lengths), ...candidates.map(([, dot]) => Math.max(Math.abs(dot.x - base / 2), Math.abs(dot.y))));
  const scale = Math.min((width - 2 * margin) / (base + 2 * reach), (height - 2 * margin) / (2 * reach));
  const x = (value: number) => width / 2 + scale * (value - base / 2);
  const y = (value: number) => height / 2 - scale * value;
  const pickable = !disabled && !!state?.points && !state.selected;
  const point = state?.points && state.selected ? state.points[state.selected] : null;
  const hitRadius = candidates.length > 1 ? Math.min(16, Math.abs(candidates[0][1].y) * scale * 0.85) : 16;

  return <svg className="tutor-drawing-plot" viewBox={`0 0 ${width} ${height}`} data-editable={pickable}
    role="img" aria-labelledby={title}>
    <title id={title}>삼각형 작도판</title>
    <rect className="tutor-drawing-field" x="1" y="1" width={width - 2} height={height - 2} rx="8" />
    {state && <>
      <line className="tutor-drawing-result" x1={x(0)} x2={x(base)} y1={y(0)} y2={y(0)} />
      {([state.leftRadius, state.rightRadius] as const).map((radius, index) => radius !== undefined &&
        <circle key={index} cx={x(index === 0 ? 0 : base)} cy={y(0)} r={radius * scale}
          fill="none" stroke={index === 0 ? "#536d9d" : "#587861"} strokeWidth="1.5" strokeDasharray="5 4" />)}
      {Array.from(state.rays, ([vertex, ray]) => {
        const from = vertex === state.left ? 0 : base;
        return <line key={vertex} x1={x(from)} y1={y(0)} x2={x(from + ray.x * reach)} y2={y(ray.y * reach)}
          stroke="#536d9d" strokeWidth="1.5" strokeDasharray="5 4" />;
      })}
      {point && <>
        {([state.left, state.right] as const).map((vertex, index) => state.joins.has(vertex) &&
          <line key={vertex} className="tutor-drawing-result" x1={x(index === 0 ? 0 : base)} y1={y(0)}
            x2={x(point.x)} y2={y(point.y)} />)}
        <g className="tutor-drawing-point">
          <circle cx={x(point.x)} cy={y(point.y)} r="5" />
          <text x={x(point.x) + 8} y={y(point.y) + (point.y > 0 ? -8 : 15)}>{state.third}</text>
        </g>
      </>}
      {state.points && !state.selected && <g className="tutor-drawing-point">
        {candidates.map(([side, dot]) => <g key={side}
          onClick={pickable ? () => onPick(side) : undefined}>
          <circle cx={x(dot.x)} cy={y(dot.y)} r={Math.min(5.5, hitRadius)} className="is-open" />
          <circle cx={x(dot.x)} cy={y(dot.y)} r={hitRadius} style={{ fill: "transparent", stroke: "none" }} />
        </g>)}
      </g>}
      <g className="tutor-drawing-point">
        <circle cx={x(0)} cy={y(0)} r="5" /><text x={x(0) - 12} y={y(0) - 8}>{state.left}</text>
        <circle cx={x(base)} cy={y(0)} r="5" /><text x={x(base) + 6} y={y(0) - 8}>{state.right}</text>
      </g>
    </>}
  </svg>;
}

export function TutorConstructionAnswer({ drawing, text, disabled, feedback, wrong, onChange }: Props) {
  const options = drawing.construction;
  const [actions, setActions] = useState(() => readConstructionActions(readDrawingPayload(text)?.actions));
  const [reason, setReason] = useState(() => readReason(text));
  const [center, setCenter] = useState<Vertex | "">("");
  const [radius, setRadius] = useState<Side | "">("");
  const [rayPoint, setRayPoint] = useState<Vertex | "">("");
  const [rayAngle, setRayAngle] = useState<Vertex | "">("");
  const emitted = useRef(text);
  const state = constructionState(actions, options);
  const endpoints = state ? [state.left, state.right] : [];
  const sides = constructionSides.filter(side => side in options.lengths);
  const angles = Object.keys(options.angles ?? {}) as Vertex[];
  const unusedRays = endpoints.filter(point => !state?.rays.has(point));
  const unusedCenters = endpoints.filter((point, index) => (index === 0 ? state?.leftRadius : state?.rightRadius) === undefined);
  const showArc = (angles.length === 0 && unusedCenters.length > 0)
    || (angles.length === 1 && state?.leftRadius === undefined && state?.rightRadius === undefined);
  const pointsReady = angles.length ? (!showArc && state?.rays.size === angles.length) : unusedCenters.length === 0;
  const sideLabel = (side: Side) => `${sideVertices[side].join("")} · ${options.lengths[side]}`;

  useEffect(() => {
    if (text === emitted.current) return;
    emitted.current = text;
    setActions(readConstructionActions(readDrawingPayload(text)?.actions));
    setReason(readReason(text));
    setCenter("");
    setRadius("");
    setRayPoint("");
    setRayAngle("");
  }, [text]);

  function apply(next: ConstructionAction[], nextReason = reason) {
    setActions(next);
    setReason(nextReason);
    const serialized = serializeConstruction(next, nextReason);
    emitted.current = serialized;
    onChange(serialized);
    setCenter("");
    setRadius("");
    setRayPoint("");
    setRayAngle("");
  }

  function add(action: ConstructionAction) {
    if (!disabled) apply([...actions, action]);
  }

  return <fieldset className="tutor-drawing" disabled={disabled}>
    <legend>삼각형 작도하기</legend>
    <ConstructionPlot state={state} options={options} disabled={disabled}
      onPick={side => add({ kind: "intersection", side })} />
    {!state && <div className="tutor-drawing-controls" role="group" aria-label="기준 선분 고르기">
      <p className="solution-help">기준으로 삼을 변의 길이를 옮겨 그려 보세요.</p>
      {sides.map(side => <button key={side} type="button" className="solution-button is-secondary"
        onClick={() => add({ kind: "base", length: side })}>{sideLabel(side)}</button>)}
    </div>}
    {state && showArc && <div className="tutor-drawing-controls">
      <label className="solution-label">원의 중심
        <select className="solution-input" value={center} onChange={event => setCenter(event.target.value as Vertex | "")}>
          <option value="">점 선택</option>
          {unusedCenters.map(point => <option key={point}>{point}</option>)}
        </select>
      </label>
      <label className="solution-label">반지름
        <select className="solution-input" value={radius} onChange={event => setRadius(event.target.value as Side | "")}>
          <option value="">길이 선택</option>
          {sides.map(side => <option key={side} value={side}>{sideLabel(side)}</option>)}
        </select>
      </label>
      <button type="button" className="solution-button is-secondary" disabled={!center || !radius}
        onClick={() => { if (center && radius) add({ kind: "arc", center, length: radius }); }}>원 그리기</button>
    </div>}
    {state && angles.length > state.rays.size && <div className="tutor-drawing-controls">
      <label className="solution-label">각을 옮길 꼭짓점
        <select className="solution-input" value={rayPoint} onChange={event => setRayPoint(event.target.value as Vertex | "")}>
          <option value="">점 선택</option>
          {unusedRays.map(point => <option key={point}>{point}</option>)}
        </select>
      </label>
      <label className="solution-label">옮길 각의 크기
        <select className="solution-input" value={rayAngle} onChange={event => setRayAngle(event.target.value as Vertex | "")}>
          <option value="">각 선택</option>
          {angles.map(point => <option key={point} value={point}>∠{point} · {options.angles?.[point]}°</option>)}
        </select>
      </label>
      {(["upper", "lower"] as const).map(side => <button key={side} type="button" className="solution-button is-secondary"
        disabled={!rayPoint || !rayAngle} onClick={() => {
          if (rayPoint && rayAngle) add({ kind: "ray", from: rayPoint, angle: rayAngle, side });
        }}>{side === "upper" ? "위쪽" : "아래쪽"}으로 각 옮기기</button>)}
    </div>}
    {state && pointsReady && !state.selected && <div className="tutor-drawing-controls">
      {state.points ? (Object.keys(state.points) as Intersection[]).map(side =>
        <button key={side} type="button" className="solution-button is-secondary"
          onClick={() => add({ kind: "intersection", side })}>{intersectionNames[side]} 선택</button>)
        : <p className="solution-help">{angles.length ? "옮긴 각의 방향과 교점 위치를 확인해 주세요." : "두 원의 중심과 반지름을 다시 확인해 주세요."}</p>}
    </div>}
    {state?.selected && <div className="tutor-drawing-controls">
      {endpoints.filter(point => !state.joins.has(point)).map(point =>
        <button key={point} type="button" className="solution-button is-secondary"
          onClick={() => add({ kind: "join", from: point })}>{point}와 {state.third} 잇기</button>)}
    </div>}
    {options.explanation && state?.joins.size === 2 && <label className="solution-label">
      새 꼭짓점이 어떤 두 대상의 교점인지 적어 주세요.
      <input className="solution-input" value={reason} maxLength={80}
        onChange={event => apply(actions, event.target.value)} />
    </label>}
    {actions.length > 0 && <div className="tutor-drawing-controls">
      <button type="button" className="solution-button is-quiet" onClick={() => apply(actions.slice(0, -1))}>직전 조작 취소</button>
      <button type="button" className="solution-button is-quiet" onClick={() => apply([], "")}>모두 지우기</button>
    </div>}
    {feedback && <div className={`solution-notice${wrong ? " is-error" : ""}`} role="status"><TutorText text={feedback} generated /></div>}
  </fieldset>;
}

function readReason(text: string) {
  const reason = readDrawingPayload(text)?.reason;
  return typeof reason === "string" ? reason : "";
}
