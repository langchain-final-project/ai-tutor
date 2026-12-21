import type { Step } from "./api/solutionFlow";
import { alignNotebookLines } from "./notebook-work.ts";

type Line = Pick<Step, "text" | "state">;
type Band = { top: number; bottom: number; digest: string };
type Region = Band & { lines: Step[] };

// 재인식 비교 기준은 교정 전 OCR 원문
// 수동 삭제까지 반영한 현재 학생 초안 우선
export type InkPageCache = {
  version: 1;
  pageId: string;
  hash: string;
  hasDiagram: boolean;
  regions: Region[];
};
type PageInput = {
  pageId: string;
  canvas: HTMLCanvasElement;
  hash: string;
  hasDiagram: boolean;
  previousSteps: Step[];
  cache?: InkPageCache;
  previousHash?: string;
  previousCanvas?: HTMLCanvasElement;
  recognize: (canvas: HTMLCanvasElement) => Promise<Line[]>;
};
type Reading = {
  cache: InkPageCache;
  steps: Step[];
  conflicts: string[];
  suggestions: Record<string, string>;
};

// 배율·스크롤·획 순서에 따른 오탐 방지를 위해 배경과 지우개, 실행 취소까지 반영한 최종 픽셀로 비교
async function inkBands(canvas: HTMLCanvasElement): Promise<Band[]> {
  const { width, height } = canvas;
  const pixels = canvas.getContext("2d")?.getImageData(0, 0, width, height).data;
  if (!pixels) throw new Error("필기 영역을 확인하지 못했어요. 다시 시도해 주세요.");
  const gap = Math.max(8, Math.round(width * 0.018));
  const rows: { top: number; bottom: number }[] = [];
  for (let y = 0; y < height; y++) {
    const end = (y + 1) * width * 4;
    for (let i = end - width * 4; i < end; i += 4) {
      if (pixels[i + 3] < 16 || Math.min(pixels[i], pixels[i + 1], pixels[i + 2]) > 239) continue;
      const row = rows.at(-1);
      if (row && y - row.bottom < gap) row.bottom = y + 1;
      else rows.push({ top: y, bottom: y + 1 });
      break;
    }
  }
  return Promise.all(rows.map(async ({ top, bottom }) => {
    const bytes = pixels.subarray(top * width * 4, bottom * width * 4);
    const hash = await crypto.subtle.digest("SHA-256", bytes);
    const digest = Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, "0")).join("");
    return { top, bottom, digest };
  }));
}

function span(bands: Band[]): Band {
  return {
    top: bands[0].top, bottom: bands[bands.length - 1].bottom,
    digest: bands.map(b => b.top + ":" + b.digest).join("/"),
  };
}

// 분수나 인접 수식의 이미지 구간 수가 OCR 줄 수와 다를 때 묶음 유지
function bind(bands: Band[], lines: Step[], diagram: boolean): Region[] {
  if (!bands.length) return [];
  if (diagram || bands.length !== lines.length) return [{ ...span(bands), lines }];
  return bands.map((band, i) => ({ ...span([band]), lines: [lines[i]] }));
}

function cropped(canvas: HTMLCanvasElement, band: Band) {
  const target = canvas.ownerDocument.createElement("canvas");
  const height = band.bottom - band.top;
  target.width = canvas.width;
  target.height = Math.max(160, height + 64);
  const context = target.getContext("2d");
  if (!context) throw new Error("필기 이미지를 준비하지 못했어요.");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, target.width, target.height);
  // 인접 수식을 제외하고 인식 영역에 흰 여백 추가
  context.drawImage(canvas, 0, band.top, canvas.width, height,
    0, Math.floor((target.height - height) / 2), target.width, height);
  return target;
}

function validCache(cache: InkPageCache | undefined, pageId: string) {
  return cache?.version === 1 && cache.pageId === pageId && Array.isArray(cache.regions)
    && cache.regions.every(r => r && Number.isInteger(r.top) && r.bottom > r.top
      && typeof r.digest === "string" && Array.isArray(r.lines)
      && r.lines.every(s => s && typeof s.text === "string" && typeof s.id === "string"
        && s.id.startsWith(`ink-${pageId}-`)));
}

function currentLine(raw: Step, draft: Map<string, Step>) {
  const saved = draft.get(raw.id);
  if (!saved) return undefined;
  const corrected = saved.source === "corrected" || saved.text !== raw.text || saved.state !== raw.state;
  return { ...saved, source: corrected ? "corrected" as const : "handwriting" as const };
}

function mergeRead(pageId: string, incoming: Line[], old: Step[], draft: Map<string, Step>, result: Reading) {
  const fresh: Step[] = alignNotebookLines(old, incoming, pageId,
    () => crypto.randomUUID().slice(0, 100 - pageId.length - 5))
    .map(s => ({ ...s, source: "handwriting" }));
  const retained = new Map<string, Step>();
  const hidden = new Set<string>();
  const known = new Set(old.map(s => s.id));
  // OCR 줄이 분리·병합돼 기존 교정 위치가 불분명하면 원래 교정문을 남겨 사용자 확인
  for (const [index, before] of old.entries()) {
    const line = currentLine(before, draft);
    // 출처 정보가 없는 v1.0.0 초안은 재인식 결과와 다를 때 교체 전 확인
    if (line && before.source && line.source !== "corrected" && line.state !== "deleted") continue;
    let after = fresh.find(s => s.id === before.id);
    if (!after) {
      const candidate = fresh[index];
      if (candidate && !known.has(candidate.id)) {
        candidate.id = before.id;
        after = candidate;
      } else if (line && line.state !== "deleted") {
        fresh.splice(index, 0, { ...before });
      }
    }
    // 같은 위치의 새 획에는 기존 줄 ID만 재사용하고 삭제 상태는 초기화
    if (!line || line.state === "deleted" || !line.text.trim()) {
      // 여러 줄이 함께 인식돼도 내용이 같은 이웃 줄은 보존
      if (old.length > 1 && after && before.text.trim() === after.text.trim()) {
        if (line) retained.set(line.id, line);
        else hidden.add(before.id);
      }
      continue;
    }
    if (after && line.text.trim() === after.text.trim() && after.state === "active") {
      retained.set(line.id, line);
    } else {
      retained.set(line.id, { ...line, state: "uncertain" });
      result.conflicts.push(line.id);
      if (after) result.suggestions[line.id] = after.text;
    }
  }
  for (const line of fresh) {
    if (hidden.has(line.id)) continue;
    result.steps.push(retained.get(line.id) ?? line);
  }
  return fresh;
}

/** 페이지 전체 인식 성공 후에만 캐시와 초안 갱신, 튜터용 이미지는 원본 크기 유지 */
export async function readInkPage(input: PageInput): Promise<Reading> {
  const { pageId, hash, hasDiagram, previousSteps, canvas, previousHash, previousCanvas } = input;
  const prior = previousSteps.filter(s => s.id.startsWith(`ink-${pageId}-`));
  const draft = new Map(prior.map(s => [s.id, s]));
  const cache = validCache(input.cache, pageId) ? input.cache : undefined;
  const result: Reading = {
    cache: { version: 1, pageId, hash, hasDiagram, regions: [] },
    steps: [], conflicts: [], suggestions: {},
  };
  const knownIds = new Set(cache?.regions.flatMap(r => r.lines.map(s => s.id)));
  const trusted = cache && cache.hasDiagram === hasDiagram && prior.every(s => knownIds.has(s.id));
  if (trusted && hash === cache.hash) {
    return { ...result, cache, steps: prior };
  }
  const bands = await inkBands(canvas);
  if (!bands.length) return result;

  let regions = trusted ? cache.regions : undefined;
  if (!regions && prior.length && previousHash === hash) {
    result.cache.regions = bind(bands, prior, hasDiagram);
    return { ...result, steps: prior };
  }
  if (!regions && prior.length && previousCanvas && !hasDiagram) {
    regions = bind(await inkBands(previousCanvas), prior, false);
  }

  // 반복된 수식은 픽셀 해시와 세로 위치로 구분하고 인접한 변경 구간은 한 번에 인식
  const anchors = new Map<number, { region: Region; end: number }>();
  if (!hasDiagram) for (const region of regions ?? []) {
    const start = bands.findIndex(b => b.top === region.top);
    const end = bands.findIndex(b => b.bottom === region.bottom) + 1;
    if (start >= 0 && end > start && span(bands.slice(start, end)).digest === region.digest) {
      anchors.set(start, { region, end });
    }
  }
  for (let i = 0; i < bands.length;) {
    const anchor = anchors.get(i);
    if (anchor) {
      result.cache.regions.push(anchor.region);
      for (const raw of anchor.region.lines) {
        const saved = currentLine(raw, draft);
        if (saved) result.steps.push(saved);
      }
      i = anchor.end;
      continue;
    }
    const start = i++;
    while (i < bands.length && !anchors.has(i)) i++;
    const changed = bands.slice(start, i);
    const area = span(changed);
    const overlap = regions?.filter(r => r.top < area.bottom && r.bottom > area.top);
    const old = overlap ? overlap.flatMap(r => r.lines) : prior;
    const source = hasDiagram || !regions ? canvas : cropped(canvas, area);
    const incoming = await input.recognize(source);
    if (!incoming.length && (!hasDiagram || old.length)) {
      throw new Error("변경한 필기를 읽지 못했어요. 이전 풀이를 유지했어요. 다시 확인해 주세요.");
    }
    const raw = mergeRead(pageId, incoming, old, draft, result);
    result.cache.regions.push(...bind(changed, raw, hasDiagram));
  }
  return result;
}
