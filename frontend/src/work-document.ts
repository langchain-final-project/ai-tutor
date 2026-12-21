import type { Step } from "./api/solutionFlow";
import type { TutorTurn } from "./api/tutorSession";
import type { InkStroke } from "./notebook-strokes";
import type { InkPageCache } from "./notebook-regions";

export const writtenWork = (steps: Step[]) => steps.filter(s => s.text.trim() || s.state === "uncertain");
export const isInk = (s: Step) => s.id.startsWith("ink-");
export const isTranscription = (s: Step) => s.state !== "deleted" && !s.id.startsWith("ink-image-");
export const needsReading = (s: Step) => s.source === "photo" ||
  s.source === "handwriting" || (!s.source && isInk(s));

export function sameWork(a: Step[], b: Step[]) {
  // 서버가 추가한 이미지 검토 표시는 학생 편집 내역에서 제외
  const left = writtenWork(a).filter(s => !s.id.startsWith('ink-image-'));
  const right = writtenWork(b).filter(s => !s.id.startsWith('ink-image-'));
  return left.length === right.length && left.every((s,i) => s.id === right[i].id &&
    s.text === right[i].text && s.state === right[i].state &&
    (!s.source || !right[i].source || s.source === right[i].source));
}

export function editLine(step: Step, changes: Partial<Step>): Step {
  const changed = { ...step, ...changes };
  if (changes.text !== undefined && changes.text !== step.text) {
    changed.state = /[?□�]/.test(changed.text) ? "uncertain" : "active";
  }
  return { ...changed, source: needsReading(step) || step.source === "corrected" ? "corrected" : "keyboard" };
}

// 변경 없는 줄부터 대조하고 수정한 줄만 원래 필기와 연결해 사용자 확인 처리
// 새로 삽입한 줄은 키보드 입력으로 분류
export function editTranscript(previous: Step[], text: string, newId = () => crypto.randomUUID() as string): Step[] {
  const before = previous.filter(isTranscription);
  const after = text.split("\n");
  if (after.length > 100 || before.length > 100) return previous;
  const lengths = Array.from({ length: before.length + 1 }, () => new Uint8Array(after.length + 1));
  for (let i = before.length - 1; i >= 0; i--) for (let j = after.length - 1; j >= 0; j--) {
    lengths[i][j] = before[i].text === after[j] ? lengths[i+1][j+1]+1 : Math.max(lengths[i+1][j], lengths[i][j+1]);
  }
  const next: Step[] = [];
  let a = 0, b = 0;
  function replaceUntil(i: number, j: number) {
    while (b < j) {
      const value = after[b++];
      next.push(a < i ? editLine(before[a++], { text: value }) :
        { id: newId(), text: value, source: "keyboard", state: /[?□�]/.test(value) ? "uncertain" : "active" });
    }
    a = i;
  }
  let i = 0, j = 0;
  while (i < before.length && j < after.length) {
    if (before[i].text === after[j]) {
      replaceUntil(i, j);
      next.push(before[i++]); j++; a = i; b = j;
    } else if (lengths[i+1][j] >= lengths[i][j+1]) i++;
    else j++;
  }
  replaceUntil(before.length, after.length);
  return next.concat(previous.filter(s => !isTranscription(s)));
}

// 입력 순서는 기기에서 기록하고 OCR에는 이미지만 전달
export function inkOrder(regions: InkPageCache["regions"], strokes: InkStroke[]) {
  const order = new Map<string, string | null>();
  for (const region of regions) {
    const anchors = new Set<string | null>();
    for (const stroke of strokes) {
      const start = stroke.points[0];
      if (stroke.tool !== "eraser" && start && start.y >= region.top && start.y < region.bottom &&
          stroke.afterStepId !== undefined) anchors.add(stroke.afterStepId);
    }
    // 하나의 인식 영역이 키보드 입력 줄의 앞뒤에 걸치는 경우 처리
    const links = [...anchors];
    if (links.length) region.lines.forEach((line, i) =>
      order.set(line.id, links.length === region.lines.length ? links[i] : links[0]));
  }
  return order;
}

export function withEntry(steps: Step[], entry: string, newId = () => crypto.randomUUID() as string): Step[] {
  const rows = writtenWork(steps);
  if (entry.trim()) rows.push({ id: newId(), text: entry.trim(), state: "active", source: "keyboard" });
  return rows;
}

export function mergePhoto(rows: Step[], photo: Step[], replace: boolean, drawing?: Step) {
  const byId = new Map(rows.map(row => [row.id, row]));
  if (!replace) {
    const added = photo.filter(row => !byId.has(row.id));
    return added.length ? [...rows, ...added] : null;
  }
  const result = photo.map(row => {
    const old = byId.get(row.id);
    return old?.source === "corrected" && old.state !== "deleted" && row.source !== "corrected" ? old : row;
  });
  if (drawing && !result.some(row => row.id === drawing.id)) result.push(drawing);
  return result;
}

export function mergeInk(previous: Step[], ink: Step[], order: ReadonlyMap<string, string | null> = new Map()) {
  // 페이지 이동 시 수동 입력 줄끼리 덮어쓰지 않도록 수동 입력 순서를 고정하고 그 사이에 필기 배치
  const manual: Step[] = [];
  const after = new Map<string, number>();
  const old: { id: string; gap: number }[] = [];
  for (const row of previous) {
    if (isInk(row)) old.push({ id: row.id, gap: manual.length });
    else {
      if (row.text.trim() || row.state === "uncertain") manual.push(row);
      after.set(row.id, manual.length);
    }
  }
  const gaps = Array.from({ length: manual.length + 1 }, () => [] as Step[]);
  const known = new Map(old.map((row, i) => [row.id, i]));
  const present = new Set(ink.map(row => row.id));
  let limit = old.length;
  const nextAnchor = Array<number>(ink.length);
  for (let i = ink.length - 1; i >= 0; i--) {
    nextAnchor[i] = limit;
    limit = known.get(ink[i].id) ?? limit;
  }
  let nextOld = 0, lastGap = 0;
  ink.forEach((row, i) => {
    const index = known.get(row.id);
    let gap: number;
    if (index !== undefined) {
      gap = old[index].gap;
      nextOld = Math.max(nextOld, index + 1);
    } else {
      // OCR이 줄 ID를 바꾸면 남아 있는 줄 사이에서만 대체 항목 탐색
      // 이전 페이지에 추가한 새 획도 실제 입력 순서 유지
      const anchor = order.get(row.id);
      const recorded = anchor === null ? 0 : anchor !== undefined ? after.get(anchor) : undefined;
      while (nextOld < nextAnchor[i] && present.has(old[nextOld].id)) nextOld++;
      const replacement = nextOld < nextAnchor[i] ? old[nextOld++] : undefined;
      gap = recorded ?? replacement?.gap ?? (nextAnchor[i] < old.length ? lastGap : manual.length);
    }
    gaps[gap].push(row);
    lastGap = gap;
  });
  return gaps.flatMap((rows, i) => i < manual.length ? [...rows, manual[i]] : rows);
}

export function forServer<T extends Pick<TutorTurn, "steps">>(body: T, supportsSources?: boolean): T {
  return supportsSources ? body : { ...body, steps: body.steps.map(({ id, text, state }) => ({ id, text, state })) };
}

export function inputMode(steps: Step[], fallback: "handwriting" | "keyboard") {
  const used = steps.filter(row => row.state !== "deleted" && row.text.trim());
  if (used.some(needsReading)) return "handwriting";
  if (used.length && used.every(row => row.source === "keyboard" || row.source === "corrected")) return "keyboard";
  return fallback;
}

export function unchangedPrefix(before: Step[], after: Step[]) {
  let n = 0;
  while (n < before.length && n < after.length) {
    const old = before[n], row = after[n];
    if (old.id !== row.id || old.text !== row.text || old.state !== row.state ||
        (old.source && row.source && old.source !== row.source)) break;
    n++;
  }
  return n;
}
