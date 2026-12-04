export type TutorDrawing = {
  kind: "number_line" | "coordinate_plane" | "inequality_ray" | "straight_line";
  x_min: number;
  x_max: number;
  y_min?: number;
  y_max?: number;
  labels?: string[];
  subdivisions?: number;
};

type Coordinates = [string, string];
type Direction = "left" | "right";
export type DrawingDraft = {
  positions: Coordinates[];
  closed: boolean | null;
  direction: Direction | null;
};

const drawingPrefix = /^\s*(?:@drawing\s+|그래프\s*[:：]\s*)/;

function object(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}

function readPayload(text: string) {
  if (!drawingPrefix.test(text)) return null;
  try {
    const value: unknown = JSON.parse(text.replace(drawingPrefix, ""));
    return object(value);
  } catch {
    return null;
  }
}

export function isDrawingStep(text: string) {
  return readPayload(text) !== null;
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
  if (drawing.kind === "inequality_ray") return ["경계점"];
  return drawing.labels?.length ? drawing.labels : ["A"];
}

export function isNumberLine(drawing: TutorDrawing) {
  return drawing.kind === "number_line" || drawing.kind === "inequality_ray";
}

export function readDrawing(drawing: TutorDrawing, text: string): DrawingDraft {
  const payload = readPayload(text);
  const points = payload?.points;
  const labeled = object(points);
  const positions = drawingLabels(drawing).map((label, index): Coordinates => {
    if (drawing.kind === "straight_line") return coordinatePair(Array.isArray(points) ? points[index] : null);
    if (drawing.kind === "coordinate_plane") return coordinatePair(labeled?.[label]);
    return [units(drawing.kind === "inequality_ray" ? payload?.endpoint : labeled?.[label]), ""];
  });
  return {
    positions,
    closed: typeof payload?.closed === "boolean" ? payload.closed : null,
    direction: payload?.direction === "left" || payload?.direction === "right" ? payload.direction : null,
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
  const entries = drawingLabels(drawing).flatMap<readonly [string, string | Coordinates]>((label, index) => {
    const [rawX, rawY] = draft.positions[index];
    const x = coordinateText(rawX);
    if (x === null) return [];
    if (drawing.kind === "number_line") return [[label, x] as const];
    const y = coordinateText(rawY);
    return y === null ? [] : [[label, [x, y]] as const];
  });
  if (!entries.length) return "";
  const points = drawing.kind === "straight_line" ? entries.map((entry) => entry[1]) : Object.fromEntries(entries);
  return `@drawing ${JSON.stringify({ points })}`;
}

export function drawingSummary(text: string) {
  const payload = readPayload(text);
  if (!payload) return null;
  if ("points" in payload) {
    const points = Array.isArray(payload.points) ? payload.points : object(payload.points) ?? {};
    const entries = Object.entries(points).map(([label, entry]) => {
      const [x, y] = coordinatePair(entry);
      const position = units(entry) || (x && y ? `(${x}, ${y})` : "");
      return position ? `${Array.isArray(points) ? `점 ${Number(label) + 1}` : `점 ${label}`} ${position}` : "";
    }).filter(Boolean);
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

export function snapCoordinate(value: number, subdivisions: number): string {
  const numerator = Math.round(value * subdivisions);
  const gcd = (left: number, right: number): number => right ? gcd(right, left % right) : left;
  const factor = gcd(Math.abs(numerator), subdivisions);
  const denominator = subdivisions / factor;
  return denominator === 1 ? String(numerator / factor) : `${numerator / factor}/${denominator}`;
}
