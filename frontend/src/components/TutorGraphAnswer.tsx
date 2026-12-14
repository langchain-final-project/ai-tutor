import { useEffect, useId, useRef, useState } from "react";
import type { MouseEvent } from "react";
import {
  coordinateNumber, curvePreview, drawingLabels, drawingSubdivisions, drawingSummary, isNumberLine,
  pointInSvg, readDrawing, serializeDrawing, snapCoordinate,
} from "../tutor-drawing";
import type { DrawingDraft, TutorAnswerProps, TutorDrawing } from "../tutor-drawing";
import { TutorText } from "./TutorText";

type Props = TutorAnswerProps & { drawing: TutorDrawing };

type PlotProps = {
  drawing: TutorDrawing;
  draft: DrawingDraft;
  selected: number;
  disabled: boolean;
  onPick: (x: string, y: string) => void;
};

function viewportRange(low?: number, high?: number): [number, number] {
  if (low === undefined || high === undefined || !Number.isFinite(low) || !Number.isFinite(high) || high <= low) {
    return [-5, 5];
  }
  return [Math.min(low, 0), Math.max(high, 0)];
}

function axisTicks(low: number, high: number, subdivisions: number) {
  const divisions = (high - low) * subdivisions > 40 ? 1 : subdivisions;
  const stride = Math.max(1, Math.ceil((high - low) * divisions / 40));
  const first = Math.ceil(low * divisions / stride) * stride;
  const last = Math.floor(high * divisions);
  return Array.from({ length: Math.max(0, Math.floor((last - first) / stride) + 1) },
    (_, index) => (first + index * stride) / divisions);
}

function DrawingPlot({ drawing, draft, selected, disabled, onPick }: PlotProps) {
  const id = useId();
  const numberLine = isNumberLine(drawing);
  const width = 420;
  const height = numberLine ? 104 : 342;
  const [xMin, xMax] = viewportRange(drawing.x_min, drawing.x_max);
  const [yMin, yMax] = viewportRange(drawing.y_min, drawing.y_max);
  const availableWidth = width - 60;
  const availableHeight = height - 52;
  const scale = numberLine ? availableWidth / (xMax - xMin)
    : Math.min(availableWidth / (xMax - xMin), availableHeight / (yMax - yMin));
  const plotWidth = (xMax - xMin) * scale;
  const plotHeight = numberLine ? 0 : (yMax - yMin) * scale;
  const left = (width - plotWidth) / 2;
  const top = (height - plotHeight) / 2;
  const x = (value: number) => left + (value - xMin) * scale;
  const y = (value: number) => numberLine ? top : top + (yMax - value) * scale;
  const right = x(xMax);
  const bottom = top + plotHeight;
  const subdivisions = drawingSubdivisions(drawing);
  const ticksX = axisTicks(xMin, xMax, subdivisions);
  const ticksY = numberLine ? [] : axisTicks(yMin, yMax, subdivisions);
  const labels = drawingLabels(drawing);
  const points = draft.positions.map(([rawX, rawY]) => ({
    x: coordinateNumber(rawX), y: numberLine ? 0 : coordinateNumber(rawY),
  }));
  const curve = drawing.kind === "curve" ? curvePreview(points.flatMap(point => {
    if (point.x === null || point.y === null || point.x < xMin || point.x > xMax || point.y < yMin || point.y > yMax) return [];
    return [{ x: point.x, y: point.y }];
  }), draft, [xMin, xMax]) : [];
  const curveBreak = drawing.kind === "curve" && draft.connection === "separated" ? coordinateNumber(draft.breakX) : null;
  const [first, second] = points;
  let line: { x1: number; y1: number; x2: number; y2: number } | null = null;
  if (drawing.kind === "straight_line" && first.x !== null && first.y !== null && second.x !== null && second.y !== null) {
    if (first.x === second.x) {
      if (first.y !== second.y) line = { x1: x(first.x), y1: top, x2: x(first.x), y2: bottom };
    } else {
      const { x: fromX, y: fromY } = first;
      const slope = (second.y - fromY) / (second.x - fromX);
      const heightAt = (value: number) => y(fromY + slope * (value - fromX));
      line = { x1: left, y1: heightAt(xMin), x2: right, y2: heightAt(xMax) };
    }
  }

  function plotClick(event: MouseEvent<SVGSVGElement>) {
    if (disabled) return;
    const position = pointInSvg(event);
    if (!position || position.x < left || position.x > right) return;
    if (numberLine ? Math.abs(position.y - top) > 22 : position.y < top || position.y > bottom) return;
    const xValue = snapCoordinate(xMin + (position.x - left) / scale, subdivisions);
    const yValue = numberLine ? "" : snapCoordinate(yMax - (position.y - top) / scale, subdivisions);
    onPick(xValue, yValue);
  }

  return <svg className="tutor-drawing-plot" data-editable={!disabled} viewBox={`0 0 ${width} ${height}`}
    role="img" aria-labelledby={`${id}-title ${id}-description`} onClick={plotClick}>
    <title id={`${id}-title`}>{numberLine ? "수직선" : "좌표평면"}</title>
    <desc id={`${id}-description`}>
      {points.flatMap((point, index) => point.x === null || point.y === null ? []
        : [`${labels[index]} ${numberLine ? point.x : `(${point.x}, ${point.y})`}`]).join(", ") || "표시한 점 없음"}
    </desc>
    <defs>
      <marker id={`${id}-axis`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M0 0 L8 4 L0 8Z" className="tutor-drawing-arrow" />
      </marker>
      <clipPath id={`${id}-bounds`}><rect x={left} y={top} width={plotWidth} height={plotHeight} /></clipPath>
    </defs>
    <rect className="tutor-drawing-field" x={left} y={numberLine ? top - 22 : top}
      width={plotWidth} height={numberLine ? 44 : plotHeight} rx="4" />
    {!numberLine && <g className="tutor-drawing-grid">
      {ticksX.map((value) => <line key={value} x1={x(value)} x2={x(value)} y1={top} y2={bottom} />)}
      {ticksY.map((value) => <line key={value} x1={left} x2={right} y1={y(value)} y2={y(value)} />)}
    </g>}
    <g className="tutor-drawing-axis">
      <path d={`M${left - 7} ${y(0)} H${right + 10}`} markerEnd={`url(#${id}-axis)`} />
      {!numberLine && <path d={`M${x(0)} ${bottom + 7} V${top - 10}`} markerEnd={`url(#${id}-axis)`} />}
    </g>
    <g className="tutor-drawing-ticks">
      {ticksX.map((value) => <g key={value}>
        <line x1={x(value)} x2={x(value)} y1={y(0) - 3} y2={y(0) + 3} />
        {Number.isInteger(value) && scale >= 14 && <text x={x(value)} y={y(0) + 17} textAnchor="middle">{value}</text>}
      </g>)}
      {ticksY.filter((value) => value !== 0).map((value) => <g key={value}>
        <line x1={x(0) - 3} x2={x(0) + 3} y1={y(value)} y2={y(value)} />
        {Number.isInteger(value) && scale >= 14 && <text x={x(0) - 7} y={y(value) + 4} textAnchor="end">{value}</text>}
      </g>)}
      {!numberLine && <><text x={right + 14} y={y(0) + 4}>x</text><text x={x(0) + 5} y={top - 12}>y</text></>}
    </g>
    {line && <line {...line} className="tutor-drawing-result" clipPath={`url(#${id}-bounds)`} />}
    {curveBreak !== null && curveBreak >= xMin && curveBreak <= xMax && <line x1={x(curveBreak)} x2={x(curveBreak)}
      y1={top} y2={bottom} className="tutor-drawing-result" strokeDasharray="4 6" opacity=".6" />}
    {curve.map((path) => <polyline key={path[0].x} className="tutor-drawing-result" clipPath={`url(#${id}-bounds)`}
      points={path.map(point => `${x(point.x)},${y(point.y)}`).join(" ")} />)}
    {drawing.kind === "inequality_ray" && first.x !== null && first.x >= xMin && first.x <= xMax && draft.direction && <g className="tutor-drawing-result">
      <line x1={x(first.x)} x2={draft.direction === "right" ? right : left} y1={top} y2={top} />
      {draft.direction === "right" ? <path d={`M${right - 7} ${top - 4} L${right} ${top} L${right - 7} ${top + 4}`} />
        : <path d={`M${left + 7} ${top - 4} L${left} ${top} L${left + 7} ${top + 4}`} />}
    </g>}
    {points.map((point, index) => point.x === null || point.y === null || point.x < xMin || point.x > xMax ||
      !numberLine && (point.y < yMin || point.y > yMax) ? null : <g key={labels[index]} className="tutor-drawing-point">
        <circle cx={x(point.x)} cy={y(point.y)} r={index === selected ? 6 : 5}
          className={drawing.kind === "inequality_ray" ? draft.closed === null ? "is-pending" : draft.closed ? undefined : "is-open" : undefined} />
        {drawing.kind !== "inequality_ray" && <text x={x(point.x) + 8} y={y(point.y) - 8}>
          {drawing.kind === "straight_line" || drawing.kind === "curve" ? index + 1 : labels[index]}
        </text>}
      </g>)}
  </svg>;
}

export function TutorGraphAnswer({ drawing, text, disabled, feedback, wrong, onChange }: Props) {
  const [draft, setDraft] = useState(() => readDrawing(drawing, text));
  const [selected, setSelected] = useState(0);
  const emitted = useRef(text);
  const labels = drawingLabels(drawing);
  const numberLine = isNumberLine(drawing);
  const title = drawing.kind === "curve" ? "곡선 그리기"
    : drawing.kind === "straight_line" ? "직선 그리기" : numberLine ? "수직선 답안" : "좌표평면에 점 표시";
  useEffect(() => {
    if (text !== emitted.current) {
      emitted.current = text;
      setDraft(readDrawing(drawing, text));
      setSelected(0);
    }
  }, [drawing, text]);

  function apply(next: DrawingDraft) {
    setDraft(next);
    const value = serializeDrawing(drawing, next);
    emitted.current = value;
    onChange(value);
  }
  function position(index: number, value: [string, string]) {
    const positions = draft.positions.map((coords, i) => i === index ? value : coords);
    apply({ ...draft, positions });
    return positions;
  }
  function pick(x: string, y: string) {
    const positions = position(selected, [x, y]);
    const empty = positions.findIndex(([rawX, rawY]) => !rawX || !numberLine && !rawY);
    if (empty !== -1) setSelected(empty);
  }
  const [x, y] = draft.positions[selected];
  const invalidX = !!x && coordinateNumber(x) === null;
  const invalidY = !numberLine && !!y && coordinateNumber(y) === null;
  const inputErrorId = useId();

  return <fieldset className="tutor-drawing" disabled={disabled}>
    <legend>{title}</legend>
    <p className="solution-help">
      {drawing.kind === "inequality_ray" ? "경계점을 표시하고 포함 여부와 방향을 선택해 주세요."
        : drawing.kind === "straight_line" ? "직선이 지나는 서로 다른 두 점을 표시해 주세요."
        : drawing.kind === "curve" ? "곡선 위의 점을 표시하고 점들을 어떻게 연결할지 선택해 주세요."
        : "점 이름을 선택한 뒤 그래프에서 위치를 표시해 주세요."}
    </p>
    {labels.length > 1 && <div className="tutor-drawing-controls" role="group" aria-label="표시할 점">
      {labels.map((label, index) => <button type="button" key={label} className="solution-button is-secondary"
        aria-pressed={selected === index} onClick={() => setSelected(index)}>{label}</button>)}
    </div>}
    <DrawingPlot drawing={drawing} draft={draft} selected={selected} disabled={disabled} onPick={pick} />
    <div className="tutor-drawing-controls">
      <label className="solution-label">{labels[selected]}{numberLine ? " 위치" : " x좌표"}
        <input className="solution-input" type="text" maxLength={32} value={x} placeholder="정수, 소수, 분수"
          aria-invalid={invalidX || undefined} aria-describedby={invalidX ? inputErrorId : undefined}
          onChange={(event) => position(selected, [event.target.value, y])} />
      </label>
      {!numberLine && <label className="solution-label">{labels[selected]} y좌표
        <input className="solution-input" type="text" maxLength={32} value={y} placeholder="정수, 소수, 분수"
          aria-invalid={invalidY || undefined} aria-describedby={invalidY ? inputErrorId : undefined}
          onChange={(event) => position(selected, [x, event.target.value])} />
      </label>}
      {drawing.kind === "curve" && <>
        <label className="solution-label">곡선 연결
          <select className="solution-input" value={draft.connection ?? ""} onChange={(event) => {
            const value = event.target.value;
            apply({ ...draft, connection: value === "continuous" || value === "separated" ? value : null });
          }}>
            <option value="">선택</option>
            <option value="continuous">하나로 연결</option>
            <option value="separated">두 가지로 분리</option>
          </select>
        </label>
        {draft.connection === "separated" && <label className="solution-label">분리되는 x좌표
          <input className="solution-input" type="text" maxLength={32} value={draft.breakX}
            aria-invalid={!!draft.breakX && coordinateNumber(draft.breakX) === null || undefined}
            onChange={(event) => apply({ ...draft, breakX: event.target.value })} />
        </label>}
      </>}
      {drawing.kind === "inequality_ray" && <>
        <label className="solution-label">경계점 포함
          <select className="solution-input" value={draft.closed === null ? "" : String(draft.closed)}
            onChange={(event) => apply({ ...draft, closed: event.target.value === "" ? null : event.target.value === "true" })}>
            <option value="">선택</option><option value="true">포함 · 닫힌 점</option><option value="false">제외 · 열린 점</option>
          </select>
        </label>
        <label className="solution-label">방향
          <select className="solution-input" value={draft.direction ?? ""}
            onChange={(event) => apply({ ...draft, direction: event.target.value === "" ? null : event.target.value as "left" | "right" })}>
            <option value="">선택</option><option value="left">← 왼쪽</option><option value="right">오른쪽 →</option>
          </select>
        </label>
      </>}
    </div>
    {(invalidX || invalidY) && <p id={inputErrorId} className="solution-help">좌표를 정수, 소수 또는 1/2 같은 분수로 입력해 주세요.</p>}
    {!!text && <div className="tutor-drawing-controls">
      <p className="solution-help">{drawingSummary(text)}</p>
      <button type="button" className="solution-button is-quiet" onClick={() => { setSelected(0); apply(readDrawing(drawing, "")); }}>
        표시 지우기
      </button>
    </div>}
    {feedback && <div className={`solution-notice${wrong ? " is-error" : ""}`} role="status"><TutorText text={feedback} generated /></div>}
  </fieldset>;
}
