import type { ConditionExtraction } from "../types/problemCondition";

export type DiagramPoint = { name: string; x: number; y: number; given: boolean };
export type DiagramFunction = { label: string; kind: "polynomial" | "reciprocal"; coefficients: number[] };
export type Diagram = {
  points: DiagramPoint[];
  segments: { from: string; to: string; label?: string }[];
  circles: { center: string; radius: number }[];
  functions: DiagramFunction[];
  rightAngles: { vertex: string; arms: [string, string] }[];
  issues: string[];
  constructed: boolean;
  status: "ready" | "unsupported" | "conflict";
};

// This is a display adapter. Generated coordinates never become solver premises.
// Only explicitly supported notation is accepted; no eval or inferred measurements.
const numeric = String.raw`[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:\/[+-]?(?:\d+(?:\.\d+)?|\.\d+))?`;
const scalarToken = String.raw`\(?${numeric}\)?`;
const scalarEnd = String.raw`(?![\d./A-Za-z+*^=()-])(?!\s*[+*/^=-])`;
const close = (a: number, b: number) => Math.abs(a - b) <= Number.EPSILON * 128 * Math.max(1, Math.abs(a), Math.abs(b));

export function normalizeDiagramText(text: string): string {
  return text.replace(/\\(?:left|right|,|;|!|quad|qquad)/g, "")
    .replace(/\\(?:overline|mathrm|text)\{([^{}]*)\}/g, "$1")
    .replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, "($1/$2)")
    .replace(/\\(?:angle|triangle)/g, (v) => v === "\\angle" ? "∠" : "△")
    .replace(/\\(?:cdot|times)/g, "*").replace(/\\[()[\]]/g, "")
    .replace(/\^\{2\}|²/g, "^2").replace(/[−－]/g, "-").replace(/[＝]/g, "=")
    .replace(/[，]/g, ",").replace(/[：]/g, ":").replace(/[°]/g, "도");
}

export function readScalar(raw: string): number | null {
  let value = raw.replace(/\s/g, "");
  if (value.startsWith("(") && value.endsWith(")")) value = value.slice(1, -1);
  if (!new RegExp(`^${numeric}$`).test(value)) return null;
  const [a, b] = value.split("/").map(Number);
  const result = b === undefined ? a : a / b;
  return Number.isFinite(result) ? result : null;
}

export function readFunction(raw: string): DiagramFunction | null {
  let expression = normalizeDiagramText(raw).replace(/\s/g, "");
  if (!expression.startsWith("y=")) return null;
  expression = expression.slice(2);
  const reciprocal = expression.match(new RegExp(`^\\(?(${numeric})/x\\)?$`));
  if (reciprocal) {
    const a = readScalar(reciprocal[1]);
    return a === null ? null : { label: raw.trim(), kind: "reciprocal", coefficients: [a] };
  }
  // Parentheses are permitted only around a numeric fraction coefficient.
  expression = expression.replace(new RegExp(`\\((${numeric})\\)`, "g"), "$1");
  if (/[^0-9.x^+*/-]/.test(expression) || !expression) return null;
  const terms = expression.match(/[+-]?[^+-]+/g);
  if (!terms || terms.join("") !== expression) return null;
  const coefficients = [0, 0, 0];
  for (let term of terms) {
    let sign = 1;
    if (term[0] === "+" || term[0] === "-") { sign = term[0] === "-" ? -1 : 1; term = term.slice(1); }
    let degree = 0;
    if (term.endsWith("x^2")) { degree = 2; term = term.slice(0, -3); }
    else if (term.endsWith("x")) { degree = 1; term = term.slice(0, -1); }
    else if (term.includes("x")) return null;
    if (degree && term.endsWith("*")) term = term.slice(0, -1);
    const value = degree && !term ? 1 : readScalar(term);
    if (value === null) return null;
    coefficients[degree] += sign * value;
  }
  return coefficients.every(Number.isFinite)
    ? { label: raw.trim(), kind: "polynomial", coefficients } : null;
}

export function functionValue(fn: DiagramFunction, x: number): number {
  if (fn.kind === "reciprocal") return x === 0 ? NaN : fn.coefficients[0] / x;
  return fn.coefficients[0] + fn.coefficients[1] * x + fn.coefficients[2] * x * x;
}

type Input = { text: string; extraction?: ConditionExtraction | null };
export function buildDiagram({ text, extraction }: Input): Diagram {
  const result: Diagram = { points: [], segments: [], circles: [], functions: [], rightAngles: [], issues: [], constructed: false, status: "unsupported" };
  const pointMap = new Map<string, DiagramPoint>();
  const lengths = new Map<string, number>();
  const radii = new Map<string, number>();
  const rightAngles = new Map<string, [string, string]>();
  const angles = new Map<string, { names: string; value: number }>();
  const issue = (value: string) => { if (!result.issues.includes(value)) result.issues.push(value); };
  const conflict = (value: string) => { result.status = "conflict"; issue(value); };
  const point = (name: string, x: number | null, y: number | null) => {
    if (x === null || y === null) { issue(`${name}의 좌표 값을 읽을 수 없어요.`); return; }
    const previous = pointMap.get(name);
    if (previous && (!close(previous.x, x) || !close(previous.y, y))) conflict(`점 ${name}의 좌표가 서로 달라요.`);
    else pointMap.set(name, { name, x, y, given: true });
  };
  const length = (names: string, value: number | null) => {
    if (value === null || value <= 0) { conflict(`${names}의 길이는 양수여야 해요.`); return; }
    const key = names.split("").sort().join("");
    if (names[0] === names[1]) { conflict("서로 다른 두 점의 길이가 필요해요."); return; }
    if (lengths.has(key) && !close(lengths.get(key)!, value)) conflict(`${names}의 길이 조건이 서로 달라요.`);
    else lengths.set(key, value);
  };
  const radius = (center: string, value: number | null) => {
    if (value === null || value <= 0) { conflict(`원 ${center}의 반지름은 양수여야 해요.`); return; }
    if (radii.has(center) && !close(radii.get(center)!, value)) conflict(`원 ${center}의 반지름 조건이 서로 달라요.`);
    else radii.set(center, value);
  };
  const angle = (names: string, value: number | null) => {
    if (value === null || value <= 0 || value >= 180 || new Set(names).size !== 3) { conflict("각도 조건을 다시 확인해 주세요."); return; }
    const angleKey = `${names[1]}:${[names[0], names[2]].sort().join("")}`;
    if (angles.has(angleKey) && !close(angles.get(angleKey)!.value, value)) conflict("같은 각의 크기 조건이 서로 달라요.");
    angles.set(angleKey, { names, value });
    if (!close(value, 90)) { issue("좌표가 없는 도형은 세 변 또는 직각과 두 변이 있을 때 그릴 수 있어요."); return; }
    const vertex = names[1], arms: [string, string] = [names[0], names[2]].sort() as [string, string];
    rightAngles.set(`${vertex}:${arms.join("")}`, arms);
  };
  const records = [normalizeDiagramText(text)];
  if (extraction?.status === "completed") {
    for (const c of extraction.conditions) {
      const value = normalizeDiagramText(c.value);
      const label = normalizeDiagramText(c.label);
      // A separate label may supply the identity, but never a missing number.
      if (c.kind === "point" && !/[A-Z]\s*\(/.test(value)) {
        const name = label.match(/(?:점\s*)?\b([A-Z])\b/);
        if (name && /^\s*\(/.test(value)) records.push(`${name[1]}${value}`);
      }
      if (c.kind === "length" && readScalar(value) !== null) {
        const names = label.match(/\b([A-Z]{2})\b/);
        if (names) length(names[1], readScalar(value));
      }
      if (c.kind === "radius" && readScalar(value) !== null) {
        const name = label.match(/(?:원|중심)\s*([A-Z])/);
        if (name) radius(name[1], readScalar(value));
        else issue("원을 그리려면 반지름과 중심 점 이름이 필요해요.");
      }
      if (c.kind === "angle") {
        const names = label.match(/(?:∠|각\s*)?\b([A-Z]{3})\b/);
        if (names && readScalar(value.replace(/도\s*$/, "")) !== null) angle(names[1], readScalar(value.replace(/도\s*$/, "")));
      }
      records.push(value);
    }
  }
  const all = records.join("\n");
  for (const m of all.matchAll(new RegExp(`(?:^|[^A-Za-z])([A-Z])\\s*\\(\\s*(${scalarToken})\\s*,\\s*(${scalarToken})\\s*\\)`, "g"))) point(m[1], readScalar(m[2]), readScalar(m[3]));
  for (const m of all.matchAll(new RegExp(`(?:^|[^A-Za-z])([A-Z]{2})\\s*=\\s*(${scalarToken})${scalarEnd}`, "g"))) length(m[1], readScalar(m[2]));
  for (const m of all.matchAll(new RegExp(`(?:∠|각\\s*)([A-Z]{3})\\s*=\\s*(${scalarToken})(?:\\s*도)?${scalarEnd}`, "g"))) angle(m[1], readScalar(m[2]));
  for (const m of all.matchAll(new RegExp(`원\\s*([A-Z])(?:의)?\\s*반지름(?:은|는|:|=)?\\s*(${scalarToken})${scalarEnd}`, "g"))) radius(m[1], readScalar(m[2]));
  for (const m of all.matchAll(/(?:^|[^A-Za-z])y\s*=\s*([^\n;가-힣。,]+)/g)) {
    const raw = `y=${m[1].replace(/[\s.$]+$/, "")}`;
    const fn = readFunction(raw);
    if (!fn) issue("일차·이차 다항식과 y=a/x 형태의 함수만 표시할 수 있어요.");
    else if (!result.functions.some((f) => f.kind === fn.kind && f.coefficients.every((n, i) => n === fn.coefficients[i]))) result.functions.push(fn);
  }
  if (result.functions.length && /정의역|구간|x\s*(?:[<>≤≥]|\\(?:leq?|geq?|in))|[<>≤≥]\s*x/.test(all)) {
    result.functions = [];
    issue("정의역·구간 조건이 있는 그래프는 아직 표시하지 않아요. 원본의 범위를 확인해 주세요.");
  }
  // A triangle can be constructed from three known sides or a right angle and
  // two known sides. Coordinates are placement choices, not given coordinates.
  const names = [...new Set([...lengths.keys()].join("").split(""))].sort();
  if (names.length === 3 && !names.some((n) => pointMap.has(n))) {
    let [a, b, c] = names;
    const side = (x: string, y: string) => lengths.get([x, y].sort().join(""));
    let ab = side(a, b), ac = side(a, c), bc = side(b, c);
    const right = [...rightAngles].find(([key, arms]) => names.includes(key[0]) && arms.every((n) => names.includes(n)));
    if (right) {
      a = right[0][0]; [b, c] = right[1];
      ab = side(a, b); ac = side(a, c); bc = side(b, c);
      if (ab !== undefined && ac !== undefined) {
        const expected = Math.hypot(ab, ac);
        if (bc !== undefined && !close(bc, expected)) conflict("직각과 변의 길이 조건이 서로 맞지 않아요.");
        bc = expected;
      } else if (bc !== undefined && (ab !== undefined || ac !== undefined)) {
        if (ab !== undefined && bc > ab) ac = Math.sqrt((bc - ab) * (bc + ab));
        else if (ac !== undefined && bc > ac) ab = Math.sqrt((bc - ac) * (bc + ac));
        else conflict("빗변은 다른 변보다 길어야 해요.");
      }
    }
    if (ab !== undefined && ac !== undefined && bc !== undefined && result.status !== "conflict") {
      if (!(ab + ac > bc && ab + bc > ac && ac + bc > ab)) conflict("세 변으로 삼각형을 만들 수 없어요.");
      else {
        const x = (ab * ab + ac * ac - bc * bc) / (2 * ab);
        const y = Math.sqrt(Math.max(0, (ac - x) * (ac + x)));
        if (![x, y].every(Number.isFinite) || y === 0) conflict("좌표를 안정적으로 계산할 수 없어요.");
        else {
          pointMap.set(a, { name: a, x: 0, y: 0, given: false });
          pointMap.set(b, { name: b, x: ab, y: 0, given: false });
          pointMap.set(c, { name: c, x, y, given: false });
          result.constructed = true;
          for (const [u, v] of [[a, b], [a, c], [b, c]]) result.segments.push({ from: u, to: v, label: side(u, v)?.toString() });
        }
      }
    } else if (result.status !== "conflict") issue("삼각형을 배치하려면 세 변의 길이 또는 직각과 두 변의 길이가 필요해요.");
  }
  for (const [key, value] of lengths) {
    const a = pointMap.get(key[0]), b = pointMap.get(key[1]);
    if (!a || !b) { issue(`${key}의 두 점 위치를 아직 정할 수 없어요.`); continue; }
    if (!close(Math.hypot(a.x - b.x, a.y - b.y), value)) conflict(`${key}의 좌표와 길이 조건이 서로 맞지 않아요.`);
    if (!result.segments.some((s) => [s.from, s.to].sort().join("") === key)) result.segments.push({ from: key[0], to: key[1], label: String(value) });
  }
  for (const m of all.matchAll(/(?:△|삼각형\s*)([A-Z]{3})/g)) {
    if (new Set(m[1]).size !== 3) { conflict("삼각형의 점 이름을 확인해 주세요."); continue; }
    const [a, b, c] = m[1].split("").map((name) => pointMap.get(name));
    if (a && b && c && close((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x), 0)) conflict("세 점이 일직선 위에 있어 삼각형을 만들 수 없어요.");
    for (const [a, b] of [[m[1][0], m[1][1]], [m[1][1], m[1][2]], [m[1][2], m[1][0]]]) {
      if (pointMap.has(a) && pointMap.has(b) && !result.segments.some((s) => (s.from === a && s.to === b) || (s.from === b && s.to === a))) result.segments.push({ from: a, to: b });
    }
  }
  for (const [key, arms] of rightAngles) {
    const vertex = key[0], a = pointMap.get(arms[0]), b = pointMap.get(vertex), c = pointMap.get(arms[1]);
    if (!a || !b || !c) { issue("직각을 표시할 세 점의 위치가 필요해요."); continue; }
    const lengthA = Math.hypot(a.x - b.x, a.y - b.y), lengthC = Math.hypot(c.x - b.x, c.y - b.y);
    const dot = (a.x - b.x) * (c.x - b.x) + (a.y - b.y) * (c.y - b.y);
    if (!lengthA || !lengthC || !close(dot / (lengthA * lengthC), 0)) conflict("점의 좌표가 직각 조건과 맞지 않아요.");
    else result.rightAngles.push({ vertex, arms });
  }
  for (const [center, r] of radii) {
    if (pointMap.has(center)) result.circles.push({ center, radius: r });
    else issue(`원 ${center}의 중심 좌표가 필요해요.`);
  }
  for (const { names, value } of angles.values()) {
    const a = pointMap.get(names[0]), b = pointMap.get(names[1]), c = pointMap.get(names[2]);
    if (!a || !b || !c) continue;
    const u = Math.hypot(a.x - b.x, a.y - b.y), v = Math.hypot(c.x - b.x, c.y - b.y);
    const cosine = ((a.x - b.x) * (c.x - b.x) + (a.y - b.y) * (c.y - b.y)) / (u * v);
    if (!u || !v || !close(cosine, Math.cos(value * Math.PI / 180))) conflict("점의 위치와 각도 조건이 서로 맞지 않아요.");
  }
  result.points = [...pointMap.values()];
  if (/\b[A-Z]{2}\s*=\s*[\d.]+\s*(?:cm|mm|m)\b/.test(all)) issue("길이 단위가 붙은 표기는 아직 좌표 계산에 사용하지 않아요. 원본의 단위를 확인해 주세요.");
  if (result.status !== "conflict" && (result.points.length || result.functions.length)) result.status = "ready";
  return result;
}

export function diagramBounds(diagram: Diagram): [number, number, number, number] {
  const xs = diagram.points.map((p) => p.x), ys = diagram.points.map((p) => p.y);
  for (const circle of diagram.circles) {
    const p = diagram.points.find((point) => point.name === circle.center)!;
    xs.push(p.x - circle.radius, p.x + circle.radius); ys.push(p.y - circle.radius, p.y + circle.radius);
  }
  if (diagram.functions.length || !xs.length) { xs.push(-5, 5); ys.push(-5, 5); }
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const span = Math.max(maxX - minX, maxY - minY, 1), pad = span / 5;
  return [minX - pad, maxY + pad, maxX + pad, minY - pad];
}
