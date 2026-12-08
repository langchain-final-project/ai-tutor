import type { ConstructionOptions } from "./construction-drawing";
import type { StatisticsDrawingOptions } from "./statistics-drawing";

export type TutorDrawing = {
  kind: "number_line" | "coordinate_plane" | "inequality_ray" | "straight_line" | "curve" | "statistics"
    | "construction" | "radical_position" | "statistical_inquiry";
  x_min: number;
  x_max: number;
  y_min?: number;
  y_max?: number;
  labels?: string[];
  subdivisions?: number;
  statistics?: StatisticsDrawingOptions;
  construction?: ConstructionOptions;
  inquiry_groups?: [{ name: string; values: string }, { name: string; values: string }];
};

export type TutorAnswerProps = {
  text: string;
  disabled: boolean;
  feedback?: string;
  wrong?: boolean;
  onChange: (text: string) => void;
};

type Coordinates = [string, string];
type Direction = "left" | "right";
type Connection = "continuous" | "separated";
export type DrawingDraft = {
  positions: Coordinates[];
  closed: boolean | null;
  direction: Direction | null;
  connection: Connection | null;
  breakX: string;
};

const drawingPrefix = /^\s*(?:@drawing\s+|그래프\s*[:：]\s*)/;

function object(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}

export function readDrawingPayload(text: string) {
  if (!drawingPrefix.test(text)) return null;
  try {
    const value: unknown = JSON.parse(text.replace(drawingPrefix, ""));
    return object(value);
  } catch {
    return null;
  }
}

export function isDrawingStep(text: string) {
  return readDrawingPayload(text) !== null;
}

export function pointInSvg({ currentTarget, clientX, clientY }: {
  currentTarget: SVGSVGElement; clientX: number; clientY: number;
}) {
  const matrix = currentTarget.getScreenCTM();
  if (!matrix) return null;
  const point = currentTarget.createSVGPoint();
  point.x = clientX;
  point.y = clientY;
  return point.matrixTransform(matrix.inverse());
}

export function coordinateText(value: string): string | null {
  const text = value.trim().replaceAll("−", "-").replace(/\s*\/\s*/g, "/");
  if (text.length > 32 || !/^[+-]?(?:\d+(?:\.\d+)?|\.\d+|\d+\/\d+)$/.test(text)) return null;
  if (text.includes("/") && Number(text.split("/")[1]) === 0) return null;
  return text.startsWith("+") ? text.slice(1) : text;
}

export function coordinateNumber(value: string): number | null {
  const text = coordinateText(value);
  if (text === null) return null;
  const [numerator, denominator = "1"] = text.split("/");
  return Number(numerator) / Number(denominator);
}

function units(value: unknown) {
  return typeof value === "string" ? coordinateText(value) ?? "" : "";
}

function coordinatePair(value: unknown): Coordinates {
  return Array.isArray(value) && value.length === 2 ? [units(value[0]), units(value[1])] : ["", ""];
}

export function drawingLabels(drawing: TutorDrawing): readonly string[] {
  if (drawing.kind === "straight_line") return ["첫 번째 점", "두 번째 점"];
  if (drawing.kind === "curve") return ["점 1", "점 2", "점 3", "점 4", "점 5"];
  if (drawing.kind === "inequality_ray") return ["경계점"];
  return drawing.labels?.length ? drawing.labels : ["A"];
}

export function isNumberLine(drawing: TutorDrawing) {
  return drawing.kind === "number_line" || drawing.kind === "inequality_ray";
}

function usesPointList(drawing: TutorDrawing) {
  return drawing.kind === "straight_line" || drawing.kind === "curve";
}

export function readDrawing(drawing: TutorDrawing, text: string): DrawingDraft {
  const payload = readDrawingPayload(text);
  const points = payload?.points;
  const labeled = object(points);
  const positions = drawingLabels(drawing).map((label, index): Coordinates => {
    if (usesPointList(drawing)) return coordinatePair(Array.isArray(points) ? points[index] : null);
    if (drawing.kind === "coordinate_plane") return coordinatePair(labeled?.[label]);
    return [units(drawing.kind === "inequality_ray" ? payload?.endpoint : labeled?.[label]), ""];
  });
  return {
    positions,
    closed: typeof payload?.closed === "boolean" ? payload.closed : null,
    direction: payload?.direction === "left" || payload?.direction === "right" ? payload.direction : null,
    connection: payload?.connection === "continuous" || payload?.connection === "separated" ? payload.connection : null,
    breakX: units(payload?.break_x),
  };
}

export function serializeDrawing(drawing: TutorDrawing, draft: DrawingDraft): string {
  if (drawing.kind === "inequality_ray") {
    const endpoint = coordinateText(draft.positions[0][0]);
    const { closed, direction } = draft;
    if (endpoint === null && closed === null && direction === null) return "";
    return `@drawing ${JSON.stringify({
      endpoint: endpoint ?? undefined,
      closed: closed ?? undefined,
      direction: direction ?? undefined,
    })}`;
  }
  if (drawing.kind === "curve") {
    const { connection, breakX } = draft;
    const points = draft.positions.map(([rawX, rawY]) => {
      const x = coordinateText(rawX);
      const y = coordinateText(rawY);
      return x === null || y === null ? null : [x, y];
    });
    while (points.length && points.at(-1) === null) points.pop();
    if (!points.length && !connection) return "";
    return `@drawing ${JSON.stringify({
      points,
      connection: connection ?? undefined,
      break_x: connection === "separated" ? coordinateText(breakX) ?? undefined : undefined,
    })}`;
  }
  const entries = drawingLabels(drawing).flatMap<readonly [string, string | Coordinates]>((label, index) => {
    const [rawX, rawY] = draft.positions[index];
    const x = coordinateText(rawX);
    if (x === null) return [];
    if (drawing.kind === "number_line") return [[label, x] as const];
    const y = coordinateText(rawY);
    return y === null ? [] : [[label, [x, y]] as const];
  });
  if (!entries.length) return "";
  const points = usesPointList(drawing) ? entries.map((entry) => entry[1]) : Object.fromEntries(entries);
  return `@drawing ${JSON.stringify({ points })}`;
}

export function drawingSummary(text: string) {
  const payload = readDrawingPayload(text);
  if (!payload) return null;
  if (payload.kind === "statistical_inquiry") {
    return typeof payload.question === "string" && payload.question.trim()
      ? `통계 탐구 · ${payload.question.trim()}` : "통계 탐구 답안";
  }
  if (Array.isArray(payload.actions)) {
    const actions = payload.actions.slice(0, 12).flatMap((value: unknown) => {
      const action = object(value);
      if (action?.kind === "base") return [typeof action.length === "string" ? `기준 선분 ${action.length}` : "기준 선분"];
      if (action?.kind === "arc") return [typeof action.center === "string" ? `${action.center} 중심 원호` : "원호"];
      if (action?.kind === "ray") return [typeof action.from === "string" && typeof action.angle === "string"
        ? `${action.from}에 ∠${action.angle} 옮기기` : "각 옮기기"];
      if (action?.kind === "intersection") return ["교점 선택"];
      if (action?.kind === "join") return [typeof action.from === "string" ? `${action.from}에서 선분 잇기` : "선분 잇기"];
      return [];
    });
    const reason = typeof payload.reason === "string" ? payload.reason.trim().slice(0, 80) : "";
    const work = actions.join(" → ") || "표시한 과정 없음";
    return `작도 답안 · ${work}${reason ? ` · 근거 ${reason}` : ""}`;
  }
  if (payload.kind === "radical_position") {
    const origin = units(payload.origin);
    const direction = payload.direction === "left" ? "왼쪽" : payload.direction === "right" ? "오른쪽" : "";
    const distance = typeof payload.distance === "string" ? payload.distance.slice(0, 40) : "";
    return `수직선 답안 · ${[origin && `기준점 ${origin}`, direction, distance && `거리 ${distance}`].filter(Boolean).join(" · ")}`;
  }
  if (Array.isArray(payload.rows)) {
    const completed = payload.rows.filter(row => Array.isArray(row) && row.length && row.every(cell => typeof cell === "string" && cell.trim())).length;
    return `통계 답안 · 작성한 행 ${completed}개`;
  }
  if ("points" in payload) {
    const points = Array.isArray(payload.points) ? payload.points : object(payload.points) ?? {};
    const entries = Object.entries(points).map(([label, entry]) => {
      const [x, y] = coordinatePair(entry);
      const position = units(entry) || (x && y ? `(${x}, ${y})` : "");
      return position ? `${Array.isArray(points) ? `점 ${Number(label) + 1}` : `점 ${label}`} ${position}` : "";
    }).filter(Boolean);
    if (payload.connection === "continuous") entries.push("하나로 연결");
    if (payload.connection === "separated") entries.push(units(payload.break_x) ? `x=${units(payload.break_x)}에서 분리` : "두 가지로 분리");
    return entries.length ? `그래프 답안 · ${entries.join(" · ")}` : "그래프 답안 · 표시한 점 없음";
  }
  const endpoint = units(payload.endpoint);
  const description = [
    endpoint && `경계점 ${endpoint}`,
    typeof payload.closed === "boolean" && (payload.closed ? "경계점 포함" : "경계점 제외"),
    payload.direction === "left" && "왼쪽",
    payload.direction === "right" && "오른쪽",
  ].filter(Boolean);
  return description.length ? `수직선 답안 · ${description.join(" · ")}` : "수직선 답안 · 입력 확인 필요";
}

export function drawingSubdivisions(drawing: TutorDrawing) {
  const subdivisions = drawing.subdivisions ?? 1;
  return Number.isSafeInteger(subdivisions) && subdivisions > 0 ? subdivisions : 1;
}

type PlotPoint = { x: number; y: number };

function interpolate(points: PlotPoint[], x: number) {
  return points.reduce((y, point) => y + points.reduce((term, other) => (
    other === point ? term : term * (x - other.x) / (point.x - other.x)
  ), point.y), 0);
}

export function curvePreview(points: PlotPoint[], { connection, breakX }: DrawingDraft,
  [xMin, xMax]: readonly [number, number]): PlotPoint[][] {
  const splitAt = coordinateNumber(breakX);
  const sorted = [...points].sort((a, b) => a.x - b.x);
  if (!connection || (connection === "separated" && splitAt === null)) return [];
  const groups = connection === "separated" && splitAt !== null
    ? [sorted.filter(point => point.x < splitAt), sorted.filter(point => point.x > splitAt)] : [sorted];
  return groups.filter(group => group.length >= 2 && new Set(group.map(point => point.x)).size === group.length)
    .map(group => group.slice(0, -1).flatMap((left, index) => {
      const right = group[index + 1];
      const hasBreak = connection === "separated" && splitAt !== null;
      const near = 0.05;
      const from = index > 0 ? left.x : hasBreak && left.x > splitAt ? Math.max(xMin, Math.min(left.x, splitAt + near)) : xMin;
      const to = index < group.length - 2 ? right.x : hasBreak && right.x < splitAt ? Math.min(xMax, Math.max(right.x, splitAt - near)) : xMax;
      const sample = (x: number) => {
        if (connection === "separated" && splitAt !== null) {
          const reciprocalX = (value: number) => 1 / (value - splitAt);
          const progress = (reciprocalX(x) - reciprocalX(left.x)) / (reciprocalX(right.x) - reciprocalX(left.x));
          return left.y + progress * (right.y - left.y);
        }
        const start = Math.min(index, Math.max(0, group.length - 3));
        return interpolate(group.slice(start, start + 3), x);
      };
      const samples = Array.from({ length: 33 }, (_, step) => from + (to - from) * step / 32);
      return [...new Set([...samples, left.x, right.x])].sort((a, b) => a - b).map(x => ({ x, y: sample(x) }));
    }));
}

export function snapCoordinate(value: number, subdivisions: number): string {
  const numerator = Math.round(value * subdivisions);
  const gcd = (left: number, right: number): number => right ? gcd(right, left % right) : left;
  const factor = gcd(Math.abs(numerator), subdivisions);
  const denominator = subdivisions / factor;
  return denominator === 1 ? String(numerator / factor) : `${numerator / factor}/${denominator}`;
}
