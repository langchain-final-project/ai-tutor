export type Vertex = "A" | "B" | "C";
export type Side = "a" | "b" | "c";
export type Intersection = "upper" | "lower";

export type ConstructionOptions = {
  lengths: Partial<Record<Side, number>>;
  angles?: Partial<Record<Vertex, number>>;
  explanation?: boolean;
};

export type ConstructionAction =
  | { kind: "base"; length: Side }
  | { kind: "arc"; center: Vertex; length: Side }
  | { kind: "ray"; from: Vertex; angle: Vertex; side: Intersection }
  | { kind: "intersection"; side: Intersection }
  | { kind: "join"; from: Vertex };

export const sideVertices = {
  a: ["B", "C"],
  b: ["A", "C"],
  c: ["A", "B"],
} as const;

export const constructionSides = Object.keys(sideVertices) as Side[];

export function constructionVertices(side: Side) {
  const [left, right] = sideVertices[side];
  const third = side.toUpperCase() as Vertex;
  return { left, right, third };
}

function isSide(value: unknown): value is Side {
  return value === "a" || value === "b" || value === "c";
}

function isVertex(value: unknown): value is Vertex {
  return value === "A" || value === "B" || value === "C";
}

function isIntersection(value: unknown): value is Intersection {
  return value === "upper" || value === "lower";
}

export function readConstructionActions(value: unknown): ConstructionAction[] {
  if (!Array.isArray(value) || value.length > 12) return [];
  const actions: ConstructionAction[] = [];
  for (const entry of value) {
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) return [];
    const { kind, length, center, side, from, angle } = entry as Record<string, unknown>;
    if (kind === "base" && isSide(length)) actions.push({ kind, length });
    else if (kind === "arc" && isVertex(center) && isSide(length)) actions.push({ kind, center, length });
    else if (kind === "ray" && isVertex(from) && isVertex(angle) && isIntersection(side)) actions.push({ kind, from, angle, side });
    else if (kind === "intersection" && isIntersection(side)) actions.push({ kind, side });
    else if (kind === "join" && isVertex(from)) actions.push({ kind, from });
    else return [];
  }
  return actions;
}

export function serializeConstruction(actions: ConstructionAction[], reason = "") {
  return actions.length ? `@drawing ${JSON.stringify(reason ? { actions, reason } : { actions })}` : "";
}

export function intersectionPositions(base: number, leftRadius: number, rightRadius: number) {
  if (base <= 0 || leftRadius <= 0 || rightRadius <= 0 || Math.abs(leftRadius - rightRadius) >= base || leftRadius + rightRadius <= base) return null;
  const x = (base ** 2 + leftRadius ** 2 - rightRadius ** 2) / (2 * base);
  const y = Math.sqrt(leftRadius ** 2 - x ** 2);
  return { upper: { x, y }, lower: { x, y: -y } };
}

function angleVector(degrees: number, left: boolean, side: Intersection) {
  const radians = degrees * Math.PI / 180;
  return { x: Math.cos(radians) * (left ? 1 : -1), y: Math.sin(radians) * (side === "upper" ? 1 : -1) };
}

function rayIntersection(base: number, left: { x: number; y: number }, right: { x: number; y: number }) {
  const determinant = left.x * right.y - left.y * right.x;
  if (Math.abs(determinant) < 1e-12) return null;
  const distance = base * right.y / determinant;
  const otherDistance = base * left.y / determinant;
  return distance > 0 && otherDistance > 0 ? { x: distance * left.x, y: distance * left.y } : null;
}

export function constructionState(actions: ConstructionAction[], options: ConstructionOptions) {
  const first = actions[0];
  if (first?.kind !== "base") return null;
  const base = options.lengths[first.length];
  if (base === undefined) return null;
  const { left, right, third } = constructionVertices(first.length);
  const radii = new Map<Vertex, number>();
  const rays = new Map<Vertex, { side: Intersection; x: number; y: number }>();
  let selected: Intersection | null = null;
  const joins = new Set<Vertex>();
  for (const action of actions.slice(1)) {
    if (action.kind === "arc" && (action.center === left || action.center === right)) {
      const radius = options.lengths[action.length];
      if (radius !== undefined) radii.set(action.center, radius);
    } else if (action.kind === "ray" && (action.from === left || action.from === right)) {
      const degrees = options.angles?.[action.angle];
      if (degrees !== undefined) rays.set(action.from, { side: action.side, ...angleVector(degrees, action.from === left, action.side) });
    } else if (action.kind === "intersection") {
      selected = action.side;
    } else if (action.kind === "join") {
      joins.add(action.from);
    }
  }
  const leftRadius = radii.get(left);
  const rightRadius = radii.get(right);
  const leftRay = rays.get(left);
  const rightRay = rays.get(right);
  let points: Partial<Record<Intersection, { x: number; y: number }>> | null = null;
  if (!options.angles && leftRadius !== undefined && rightRadius !== undefined) {
    points = intersectionPositions(base, leftRadius, rightRadius);
  } else if (options.angles && leftRay && rightRay && leftRay.side === rightRay.side) {
    const point = rayIntersection(base, leftRay, rightRay);
    if (point) points = { [leftRay.side]: point };
  } else if (options.angles && Object.keys(options.angles).length === 1) {
    const ray = leftRay ?? rightRay;
    const radius = leftRay ? leftRadius : rightRadius;
    if (ray && radius !== undefined) points = { [ray.side]: { x: (leftRay ? 0 : base) + ray.x * radius, y: ray.y * radius } };
  }
  return { base, left, right, third, leftRadius, rightRadius, rays, points, selected, joins };
}
