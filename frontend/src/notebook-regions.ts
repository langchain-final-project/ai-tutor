import type { Step } from "./api/solutionFlow";
import { alignNotebookLines } from "./notebook-work.ts";

type Line = Pick<Step, "text" | "state">;
type Band = { top: number; bottom: number; digest: string };
type Region = Band & { lines: Step[] };

// Keep raw OCR, never the corrected view, as the baseline for subsequent edits.
// The student's current draft is authoritative, including manually removed rows.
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

// Operate on the final raster (including legacy background images, white masks
// and undo/redo) so viewport scale, scrolling and stroke order cannot dirty it.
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

// A fraction, brace or two adjacent equations can occupy a different number of
// visual bands than OCR lines. Keep them together instead of guessing a mapping.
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
  // Add white margins without sending adjacent equations to the recognizer.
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
  // OCR can split or join a mathematical line. If an edited anchor is lost,
  // preserve the old correction for explicit confirmation instead of replacing it.
  for (const [index, before] of old.entries()) {
    const line = currentLine(before, draft);
    // v1.0.0 saved text without provenance. Ask before replacing it if the
    // new reading disagrees, without treating all legacy text as confirmed.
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
    // A deleted transcript only hides its original pixels. A new stroke in
    // that slot can reuse the aligned ID, but not its old deletion state.
    if (!line || line.state === "deleted" || !line.text.trim()) {
      // When OCR grouped several lines, a matching neighbour may be untouched.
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

/** Read one page transactionally. No mutation of the input cache or draft.
 * Page images for tutoring remain full-size even when OCR uses just a crop. */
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

  // Preserve stable anchors by exact pixel digest and vertical position, even
  // when there are repeated equations. Adjacent changed bands share one call.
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
