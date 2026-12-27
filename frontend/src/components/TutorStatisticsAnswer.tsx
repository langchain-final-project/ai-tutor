import { useEffect, useId, useRef, useState } from "react";
import type { MouseEvent } from "react";
import { blankStatisticsRow, fixedStatisticsRows, serializeStatisticsRows, statisticsFields, statisticsRowLimit, statisticsRows } from "../statistics-drawing";
import type { StatisticsDrawingOptions } from "../statistics-drawing";
import { coordinateNumber, pointInSvg, readDrawingPayload } from "../tutor-drawing";
import type { TutorAnswerProps } from "../tutor-drawing";
import { BoxWhiskerMarks } from "./BoxWhiskerMarks";
import type { BoxSummary } from "./BoxWhiskerMarks";
import { TutorText } from "./TutorText";
import "./tutor-statistics-answer.css";

type Drawing = {
  statistics: StatisticsDrawingOptions;
  x_min: number;
  x_max: number;
  y_min?: number;
  y_max?: number;
};

type Props = TutorAnswerProps & { drawing: Drawing };

const titles = {
  stem: "줄기와 잎 그리기", table: "도수분포표 만들기", histogram: "히스토그램 그리기", polygon: "도수분포다각형 그리기",
  relative_table: "상대도수 분포표 만들기", relative_polygon: "상대도수 분포 그래프 그리기",
  situation: "생활 상황 그래프 그리기", scatter: "산점도 그리기", box: "상자그림 그리기",
};
const controls = {
  stem: "같은 줄기의 잎은 한 칸에 띄어 적어 주세요.",
  table: "각 계급의 도수와 전체 합계를 적어 주세요.",
  relative_table: "각 계급의 상대도수와 합계를 분수, 소수 또는 백분율로 적어 주세요.",
  histogram: "그래프에서 막대가 놓일 위치와 높이를 찍거나 아래 칸에 경계와 높이를 적어 주세요.",
  polygon: "그래프에서 점을 찍거나 아래 칸에 점의 좌표를 적어 주세요.",
  relative_polygon: "계급의 가운데에 상대도수를 표시하고, 양 끝점을 가로축에 놓아 주세요.",
  situation: "시간에 따른 변화를 점으로 찍어 주세요. 점을 가로축 순서대로 이어요.",
  scatter: "자료의 각 순서쌍을 점으로 표시해 주세요.",
  box: "표시할 항목을 선택한 뒤 수직선을 찍거나 표에 값을 적어 주세요.",
};

const asText = (value: number) => Number(value.toFixed(5)).toString();
const LEFT = 46;
const TOP = 19;
const WIDTH = 396;
const HEIGHT = 236;
const BOTTOM = TOP + HEIGHT;
const EDGE_TOLERANCE = 2;

function axisTicks(min: number, max: number, origin: number, step: number) {
  const first = Math.ceil((min - origin) / step - 1e-8);
  const last = Math.floor((max - origin) / step + 1e-8);
  const stride = Math.max(1, Math.ceil((last - first + 1) / 18));
  return Array.from({ length: Math.max(0, Math.floor((last - first) / stride) + 1) },
    (_, index) => origin + (first + index * stride) * step);
}

function scaledX(drawing: Drawing, screenX: number) {
  const fraction = Math.max(0, Math.min(1, (screenX - LEFT) / WIDTH));
  return drawing.x_min + fraction * (drawing.x_max - drawing.x_min);
}

function snapAt(value: number, step: number, origin: number) {
  return asText(origin + Math.round((value - origin) / step) * step);
}

function Chart({ drawing, rows, disabled, onMark }: {
  drawing: Drawing; rows: string[][]; disabled: boolean; onMark: (row: string[]) => void;
}) {
  const titleId = useId();
  const statistics = drawing.statistics;
  const histogram = statistics.mode === "histogram";
  const { x_min: minX, x_max: maxX, y_min: minY = 0, y_max: maxY = 10 } = drawing;
  const step = statistics.x_tick_step ?? 1;
  const origin = statistics.x_tick_start ?? minX;
  const x = (value: number) => LEFT + (value - minX) * WIDTH / (maxX - minX);
  const y = (value: number) => BOTTOM - (value - minY) * HEIGHT / (maxY - minY);
  const xTicks = axisTicks(minX, maxX, origin, step);
  const yOrigin = statistics.y_tick_start ?? minY;
  const yTicks = axisTicks(minY, maxY, yOrigin, statistics.y_tick_step ?? Math.max(1, Math.ceil((maxY - minY) / 10)));
  const points = rows.flatMap(row => {
    const from = coordinateNumber(row[0]);
    const written = row[row.length - 1].trim().replaceAll("％", "%");
    const percent = statistics.mode === "relative_polygon" && written.endsWith("%");
    const parsed = coordinateNumber(percent ? written.slice(0, -1) : written);
    const value = percent && parsed !== null ? parsed / 100 : parsed;
    const to = histogram ? coordinateNumber(row[1]) : from;
    if (from === null || to === null || value === null || from < minX || to > maxX || to < from || value < minY || value > maxY) return [];
    return [{ from, to, value }];
  }).sort((one, two) => one.from - two.from);

  function pick(event: MouseEvent<SVGSVGElement>) {
    if (disabled) return;
    const hit = pointInSvg(event);
    if (!hit || hit.x < LEFT - EDGE_TOLERANCE || hit.x > LEFT + WIDTH + EDGE_TOLERANCE
        || hit.y < TOP - EDGE_TOLERANCE || hit.y > BOTTOM + 6) return;
    const inputX = scaledX(drawing, hit.x);
    const inputY = Math.max(minY, Math.min(maxY, minY + (BOTTOM - hit.y) * (maxY - minY) / HEIGHT));
    const total = statistics.relative_total;
    const amount = total ? `${Math.round(inputY * total)}/${total}` : snapAt(inputY, statistics.y_step ?? 1, yOrigin);
    if (histogram) {
      const index = Math.min(Math.round((maxX - origin) / step) - 1, Math.floor((inputX - origin) / step));
      const lower = origin + index * step;
      onMark([asText(lower), asText(lower + step), amount]);
    } else {
      onMark([snapAt(inputX, statistics.x_step ?? 1, origin), amount]);
    }
  }

  return <svg className="tutor-drawing-plot" data-editable={!disabled} viewBox="0 0 468 292"
    role="img" aria-labelledby={titleId} onClick={pick}>
    <title id={titleId}>{titles[statistics.mode]} 답안</title>
    <rect className="tutor-drawing-field" x={LEFT} y={TOP} width={WIDTH} height={HEIGHT} />
    <g className="tutor-drawing-grid">
      {xTicks.map(value => <line key={value} x1={x(value)} x2={x(value)} y1={TOP} y2={BOTTOM} />)}
      {yTicks.map(value => <line key={value} x1={LEFT} x2={LEFT + WIDTH} y1={y(value)} y2={y(value)} />)}
    </g>
    <path className="tutor-drawing-axis" d={`M${LEFT} ${TOP} V${BOTTOM} H${LEFT + WIDTH}`} />
    <g className="tutor-drawing-ticks">
      {xTicks.map(value => <text key={value} x={x(value)} y={BOTTOM + 17} textAnchor="middle">{asText(value)}</text>)}
      {yTicks.map(value => <text key={value} x={LEFT - 8} y={y(value) + 4} textAnchor="end">{asText(value)}</text>)}
      <text x={LEFT} y={TOP - 5}>{statistics.y_label ?? "도수"}</text>
      {statistics.x_label && <text x={LEFT + WIDTH} y={BOTTOM + 33} textAnchor="end">{statistics.x_label}</text>}
    </g>
    {histogram ? <g className="tutor-statistics-bars">
      {points.map(({ from, to, value }, index) => <rect key={index} x={x(from)} y={y(value)}
        width={x(to) - x(from)} height={Math.max(1, BOTTOM - y(value))} />)}
    </g> : <>
      {statistics.mode !== "scatter" && <polyline className="tutor-drawing-result"
        points={points.map(({ from, value }) => `${x(from)},${y(value)}`).join(" ")} />}
      <g className="tutor-drawing-point">{points.map(({ from, value }, index) => <circle key={index} cx={x(from)} cy={y(value)} r={4.5} />)}</g>
    </>}
  </svg>;
}

const BOX_FIELDS = 5;
const BOX_GROUP_HEIGHT = 55;

function boxSummary(values: (number | null)[]): BoxSummary | null {
  const [min, q1, center, q3, max] = values;
  return min != null && q1 != null && center != null && q3 != null && max != null
    && min <= q1 && q1 <= center && center <= q3 && q3 <= max ? [min, q1, center, q3, max] : null;
}

function BoxChart({ drawing, rows, selected, disabled, onPick }: {
  drawing: Drawing; rows: string[][]; selected: number; disabled: boolean; onPick: (value: string, group: number) => void;
}) {
  const titleId = useId();
  const { x_min: min, x_max: max, statistics } = drawing;
  const groups = statistics.box_groups ?? [""];
  const bottom = 90 + (groups.length - 1) * BOX_GROUP_HEIGHT;
  const x = (value: number) => LEFT + (value - min) * WIDTH / (max - min);
  const ticks = axisTicks(min, max, statistics.x_tick_start ?? min, statistics.x_tick_step ?? 1);
  const values = rows.map(([, value]) => coordinateNumber(value));

  function pick(event: MouseEvent<SVGSVGElement>) {
    if (disabled) return;
    const hit = pointInSvg(event);
    if (!hit || hit.x < LEFT - EDGE_TOLERANCE || hit.x > LEFT + WIDTH + EDGE_TOLERANCE || hit.y < 15 || hit.y > bottom + 7) return;
    const group = Math.min(groups.length - 1, Math.max(0, Math.round((hit.y - 51) / BOX_GROUP_HEIGHT)));
    onPick(snapAt(scaledX(drawing, hit.x), statistics.x_step ?? 0.5, statistics.x_tick_start ?? min), group);
  }

  return <svg className="tutor-drawing-plot" data-editable={!disabled} viewBox={`0 0 468 ${bottom + 36}`}
    role="img" aria-labelledby={titleId} onClick={pick}>
    <title id={titleId}>상자그림 답안</title>
    <rect className="tutor-drawing-field" x={LEFT} y={15} width={WIDTH} height={bottom - 15} />
    <path className="tutor-drawing-axis" d={`M${LEFT} ${bottom} H${LEFT + WIDTH}`} />
    <g className="tutor-drawing-ticks">
      {ticks.map(value => <g key={value}><path d={`M${x(value)} ${bottom - 3} v6`} />
        <text x={x(value)} y={bottom + 18} textAnchor="middle">{asText(value)}</text></g>)}
      {statistics.x_label && <text x={LEFT + WIDTH} y={bottom + 32} textAnchor="end">{statistics.x_label}</text>}
    </g>
    {groups.map((group, index) => {
      const y = 51 + index * BOX_GROUP_HEIGHT;
      const offset = index * BOX_FIELDS;
      const marks = values.slice(offset, offset + BOX_FIELDS).map(value => value != null && value >= min && value <= max ? value : null);
      const summary = boxSummary(marks);
      return <g key={group}>
        {group && <text className="tutor-drawing-ticks" x={LEFT - 10} y={y + 4} textAnchor="end">{group}</text>}
        {summary ? <BoxWhiskerMarks summary={summary} x={x} y={y} fill="#d9e8fc" />
          : <g className="tutor-drawing-point">{marks.map((value, field) => value !== null &&
            <circle key={field} cx={x(value)} cy={y} r={selected === offset + field ? 6 : 4} />)}</g>}
      </g>;
    })}
  </svg>;
}

export function TutorStatisticsAnswer({ drawing, text, disabled, feedback, wrong, onChange }: Props) {
  const options = drawing.statistics;
  const fields = statisticsFields[options.mode];
  const fixedRows = fixedStatisticsRows(options) !== null;
  const box = options.mode === "box";
  const relative = options.mode === "relative_table" || options.mode === "relative_polygon";
  const showChart = !fixedRows && options.mode !== "stem";
  const [rows, setRows] = useState(() => statisticsRows(options, readDrawingPayload(text)?.rows));
  const [selected, setSelected] = useState(0);
  const emitted = useRef(text);

  useEffect(() => {
    if (text !== emitted.current) {
      emitted.current = text;
      setRows(statisticsRows(options, readDrawingPayload(text)?.rows));
    }
  }, [options, text]);

  function apply(next: string[][]) {
    setRows(next);
    const step = serializeStatisticsRows(options, next);
    emitted.current = step;
    onChange(step);
  }

  function mark(row: string[]) {
    const position = coordinateNumber(row[0]);
    const same = rows.findIndex(value => coordinateNumber(value[0]) === position
      && (options.mode !== "scatter" || coordinateNumber(value[1]) === coordinateNumber(row[1])));
    const index = same < 0 ? rows.findIndex(value => value.every(cell => !cell)) : same;
    if (index >= 0) apply(rows.map((value, i) => i === index ? row : value));
    else if (rows.length < statisticsRowLimit) apply([...rows, row]);
  }

  function markBox(value: string, group: number) {
    const first = group * BOX_FIELDS;
    const target = first + selected % BOX_FIELDS;
    const next = rows.map(([label, current], index) => [label, index === target ? value : current]);
    apply(next);
    const groupEmpty = next.slice(first, first + BOX_FIELDS).findIndex(([, current]) => !current);
    const empty = groupEmpty >= 0 ? first + groupEmpty : next.findIndex(([, current]) => !current);
    setSelected(empty >= 0 ? empty : target);
  }

  return <fieldset className="tutor-drawing" disabled={disabled}>
    <legend>{options.box_groups ? "두 집단의 상자그림 그리기" : titles[options.mode]}</legend>
    <p className="solution-help">{controls[options.mode]}</p>
    {showChart && <Chart drawing={drawing} rows={rows} disabled={disabled} onMark={mark} />}
    {box && <BoxChart drawing={drawing} rows={rows} selected={selected} disabled={disabled} onPick={markBox} />}
    <table className="tutor-statistics-answer">
      <thead><tr>{fields.map(field => <th key={field} scope="col">{field}</th>)}{!fixedRows && <td />}</tr></thead>
      <tbody>{rows.map((row, index) => <tr key={index}>
        {row.map((value, column) => fixedRows && column === 0 ? <th key={column} scope="row">
          {box ? <button type="button" className="solution-button is-secondary" aria-pressed={index === selected}
            onClick={() => setSelected(index)}>{value}</button> : value}
        </th> :
          <td key={column}><input className="solution-input"
            aria-label={fixedRows ? `${row[0]} ${fields[column]}` : `${index + 1}행 ${fields[column]}`}
            inputMode={relative || (options.mode === "stem" && column === 1) ? "text" : showChart || box ? "decimal" : "numeric"}
            maxLength={options.mode === "stem" && column === 1 ? 100 : 18}
            value={value} onFocus={box ? () => setSelected(index) : undefined} onChange={event => apply(rows.map((current, rowIndex) => index === rowIndex
              ? current.map((cell, cellIndex) => column === cellIndex ? event.target.value : cell) : current))} /></td>)}
        {!fixedRows && <td><button type="button" className="solution-button is-quiet"
          aria-label={`${index + 1}행 지우기`}
          onClick={() => apply(rows.length === 1 ? [blankStatisticsRow(options)] : rows.filter((_, i) => i !== index))}>지우기</button></td>}
      </tr>)}</tbody>
    </table>
    <div className="tutor-drawing-controls">
      {!fixedRows && rows.length < statisticsRowLimit && <button type="button" className="solution-button is-secondary"
        onClick={() => apply([...rows, blankStatisticsRow(options)])}>행 추가</button>}
      {!!text && <button type="button" className="solution-button is-quiet" onClick={() => {
        setSelected(0);
        apply(statisticsRows(options, null));
      }}>모두 지우기</button>}
    </div>
    {feedback && <div className={`solution-notice${wrong ? " is-error" : ""}`} role="status"><TutorText text={feedback} generated /></div>}
  </fieldset>;
}
