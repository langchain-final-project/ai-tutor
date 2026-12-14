export type InkPoint = { x: number; y: number };
export type InkStroke = { points: InkPoint[]; width: number; tool?: "pen" | "eraser"; afterStepId?: string | null };

function pointDistance(point: InkPoint, a: InkPoint, b: InkPoint) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const length = dx * dx + dy * dy;
  const t = length ? Math.max(0, Math.min(1, ((point.x-a.x)*dx + (point.y-a.y)*dy)/length)) : 0;
  return (point.x-a.x-t*dx)**2 + (point.y-a.y-t*dy)**2;
}

function segmentDistance(a: InkPoint, b: InkPoint, c: InkPoint, d: InkPoint) {
  const cross = (p: InkPoint, q: InkPoint, r: InkPoint) => (q.x-p.x)*(r.y-p.y) - (q.y-p.y)*(r.x-p.x);
  const overlap = Math.max(a.x,b.x) >= Math.min(c.x,d.x) && Math.max(c.x,d.x) >= Math.min(a.x,b.x)
    && Math.max(a.y,b.y) >= Math.min(c.y,d.y) && Math.max(c.y,d.y) >= Math.min(a.y,b.y);
  if (overlap && cross(a,b,c)*cross(a,b,d) <= 0 && cross(c,d,a)*cross(c,d,b) <= 0) return 0;
  return Math.min(pointDistance(a,c,d), pointDistance(b,c,d), pointDistance(c,a,b), pointDistance(d,a,b));
}

/** Find the nearest whole ink stroke, including segments crossed between pointer events.
 * Equal-distance overlaps select the last-drawn stroke. Legacy white eraser marks
 * remain masks; they are never selected as ink or treated as recoverable geometry.
 */
export function findStrokeHit(strokes: InkStroke[], from: InkPoint, to: InkPoint, radius: number) {
  let selected = -1, nearest = Infinity;
  for (let index = strokes.length - 1; index >= 0; index--) {
    const stroke = strokes[index];
    if (stroke.tool === "eraser" || !stroke.points.length) continue;
    const limit = (Math.max(0,radius) + stroke.width/2)**2;
    let distance = pointDistance(stroke.points[0], from, to);
    for (let point = 1; point < stroke.points.length && distance > 0; point++)
      distance = Math.min(distance, segmentDistance(from, to, stroke.points[point-1], stroke.points[point]));
    if (distance <= limit && distance < nearest) { selected = index; nearest = distance; }
  }
  return selected;
}
