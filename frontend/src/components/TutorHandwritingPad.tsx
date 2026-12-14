import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { ApiError } from "../auth";
import { tutorApi } from "../api/tutorSession";
import type { NotebookPage, NotebookSummary } from "../api/tutorSession";
import { readInkPage, type InkPageCache } from "../notebook-regions";
import { inkOrder, isInk, mergeInk } from "../work-document";
import type { Step } from "../api/solutionFlow";
import { StudentIcon } from "../StudentIcon";
import { findStrokeHit } from "../notebook-strokes";
import type { InkPoint as Point, InkStroke as Stroke } from "../notebook-strokes";
import "../tutor-handwriting-pad.css";

type NotePage = { id: string; strokes: Stroke[]; scrollTop: number; hasDiagram: boolean; imageUrl?: string };
type ActivePointer = { id: number; moving: boolean; erasing: boolean; changed: boolean; lastPoint: Point; clientY: number; scrollTop: number };
type NotebookEdit = { pages: NotePage[]; currentPage: number };

// 화면 배율이 바뀌어도 저장 좌표와 페이지별 인식 이미지의 크기는 유지한다.
const PAGE_WIDTH = 1000;
const PAGE_HEIGHT = 1600;
const newPage = (): NotePage => ({ id: crypto.randomUUID(), strokes: [], scrollTop: 0, hasDiagram: false });

function paintPage(canvas: HTMLCanvasElement, strokes: Stroke[], background?: HTMLImageElement) {
  const context = canvas.getContext("2d");
  if (!context) return;
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.fillStyle = "#ffffff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  if (background) context.drawImage(background, 0, 0, canvas.width, canvas.height);
  context.setTransform(canvas.width / PAGE_WIDTH, 0, 0, canvas.height / PAGE_HEIGHT, 0, 0);
  context.strokeStyle = "#172554";
  context.fillStyle = "#172554";
  context.lineCap = "round";
  context.lineJoin = "round";
  for (const stroke of strokes) {
    const first = stroke.points[0];
    if (!first) continue;
    context.strokeStyle = stroke.tool === "eraser" ? "#ffffff" : "#172554";
    context.fillStyle = context.strokeStyle;
    context.lineWidth = stroke.width;
    context.beginPath();
    context.arc(first.x, first.y, stroke.width / 2, 0, Math.PI * 2);
    context.fill();
    context.beginPath();
    context.moveTo(first.x, first.y);
    for (const point of stroke.points.slice(1)) context.lineTo(point.x, point.y);
    context.stroke();
  }
  context.beginPath();
}

type Props = {
  sessionId: number;
  revision: number;
  loginUrl: string;
  disabled?: boolean;
  reviewing: boolean;
  onReading: (reading: boolean) => void;
  onRead?: (steps: Step[]) => void;
  expanded?: boolean;
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
  collapseDisabled?: boolean;
  storageKey?: string;
  preferLocal?: boolean;
  initialNotebook?: NotebookSummary;
  previousSteps?: Step[];
  inkCache?: InkPageCache[];
  onDirtyChange?: (dirty: boolean) => void;
  checking?: boolean;
};

export type NotebookReading = {
  steps: Step[]; notebook: NotebookPage[]; cache: InkPageCache[];
  conflicts: string[]; suggestions: Record<string, string>;
};

function png(canvas: HTMLCanvasElement) {
  return new Promise<Blob>((resolve, reject) => canvas.toBlob(blob =>
    blob ? resolve(blob) : reject(new Error("필기 이미지를 만들지 못했어요.")), "image/png"));
}
async function digest(blob: Blob) {
  const bytes = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, "0")).join("");
}
function pageData(blob: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("필기 이미지를 읽지 못했어요."));
    reader.readAsDataURL(blob);
  });
}
function pageCanvas(strokes: Stroke[], background?: HTMLImageElement) {
  const output = document.createElement("canvas");
  output.width = PAGE_WIDTH; output.height = PAGE_HEIGHT;
  // Keep fingerprint rendering on the CPU. GPU antialiasing may change the
  // original row's pixels when more strokes are batched on the same page.
  output.getContext("2d", { willReadFrequently: true });
  paintPage(output, strokes, background);
  return output;
}
export type TutorHandwritingPadHandle = { read: () => Promise<NotebookReading | null>; clear: () => void; keepLocal: () => void; markReviewed: (requestId?: string) => void };

export const TutorHandwritingPad = forwardRef<TutorHandwritingPadHandle, Props>(function TutorHandwritingPad({ sessionId, revision, loginUrl, disabled = false, reviewing, onReading, onRead,
  expanded = false, collapsed = false, onToggleCollapsed, collapseDisabled = false, storageKey, preferLocal = false, initialNotebook, previousSteps = [], inkCache = [], onDirtyChange, checking = false }: Props, ref) {
  const padRef = useRef<HTMLDivElement>(null);
  const pageMenuRef = useRef<HTMLDetailsElement>(null);
  const surfaceRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const pages = useRef<NotePage[]>([newPage()]);
  const backgrounds = useRef(new Map<string, HTMLImageElement>());
  const initialized = useRef(false);
  const dirty = useRef(false);
  const reviewedRequest = useRef<string | undefined>(initialNotebook?.request_id);
  // Reuse completed crops when a later page fails without committing half a document.
  const retryCrops = useRef(new Map<string, Pick<Step, "text" | "state">[]>());
  const identity = useRef({ sessionId, revision });
  identity.current = { sessionId, revision };
  const history = useRef<{past: NotebookEdit[]; future: NotebookEdit[]}>({past: [], future: []});
  if (!initialized.current) {
    initialized.current = true;
    let restored = false;
    try {
      const saved = storageKey ? JSON.parse(localStorage.getItem(storageKey) ?? "null") : null;
      if (saved?.version === 1 && (preferLocal || saved.dirty || saved.reviewedRequest === initialNotebook?.request_id) &&
          Array.isArray(saved.pages) && saved.pages.length > 0 && saved.pages.length <= 5 &&
          saved.pages.every((page: NotePage) => typeof page.id === "string" && /^[A-Za-z0-9_-]{1,60}$/.test(page.id) &&
            typeof page.hasDiagram === "boolean" && Array.isArray(page.strokes) && page.strokes.length <= 10000 &&
            (!page.imageUrl || page.imageUrl.length < 1400000 && (page.imageUrl.startsWith(`/api/tutor-sessions/${sessionId}/notebook-images/`) || page.imageUrl.startsWith("data:image/png;base64,"))) &&
            page.strokes.every(stroke => (stroke.tool === undefined || stroke.tool === "pen" || stroke.tool === "eraser") &&
              Number.isFinite(stroke.width) && stroke.width > 0 && stroke.width < 100 &&
              Array.isArray(stroke.points) && stroke.points.length <= 50000 && stroke.points.every(point => Number.isFinite(point.x) && Number.isFinite(point.y))))) {
        pages.current = saved.pages; dirty.current = !!saved.dirty; reviewedRequest.current = saved.reviewedRequest; restored = true;
      }
    } catch { /* A malformed browser draft never replaces the server notebook. */ }
    if (!restored && !preferLocal && initialNotebook?.pages.length) pages.current = initialNotebook.pages.map(page => ({
      id: page.id, imageUrl: page.image_url, strokes: [], scrollTop: 0, hasDiagram: page.has_diagram,
    }));
  }
  const currentPage = useRef(0);
  const activePointer = useRef<ActivePointer | null>(null);
  const request = useRef<AbortController | null>(null);
  const [open, setOpen] = useState(expanded);
  const [pageIndex, setPageIndex] = useState(0);
  const [pageCount, setPageCount] = useState(pages.current.length);
  const [tool, setTool] = useState<"pen" | "eraser" | "scroll">("pen");
  const [strokeCount, setStrokeCount] = useState(pages.current[0].strokes.length);
  const [hasDiagram, setHasDiagram] = useState(pages.current[0].hasDiagram);
  const [recognizing, setRecognizing] = useState(false);
  const [error, setError] = useState("");
  const [editNotice, setEditNotice] = useState("");
  const [canUndo, setCanUndo] = useState(pages.current[0].strokes.length > 0);
  const [canRedo, setCanRedo] = useState(false);
  const [draftSaved, setDraftSaved] = useState(!!storageKey && dirty.current);
  const [large, setLarge] = useState(false);

  const locked = disabled || recognizing || reviewing;
  const hasInk = strokeCount > 0 || !!pages.current[currentPage.current].imageUrl;

  function persist() {
    if (storageKey) try { localStorage.setItem(storageKey, JSON.stringify({version: 1, pages: pages.current, dirty: dirty.current, reviewedRequest: reviewedRequest.current})); setDraftSaved(true); }
    catch { setDraftSaved(false); setError("작성 중인 필기를 브라우저에 보관하지 못했어요. 화면을 닫기 전에 풀이를 확인해 주세요."); }
  }
  function markDirty() { dirty.current = true; onDirtyChange?.(true); persist(); }

  useImperativeHandle(ref, () => ({ read: readNotebook, clear: clearNotebook, keepLocal: markDirty,
    markReviewed: requestId => { dirty.current = false; reviewedRequest.current = requestId; onDirtyChange?.(false); persist(); },
  }));
  useEffect(() => { onDirtyChange?.(dirty.current); }, []);
  useEffect(() => {
    for (const page of pages.current) if (page.imageUrl && !backgrounds.current.has(page.id)) {
      const image = new Image();
      image.onload = () => { backgrounds.current.set(page.id, image); redrawCanvas(); };
      image.onerror = () => setError("저장된 필기를 불러오지 못했어요. 새로고침 후 다시 확인해 주세요.");
      image.src = page.imageUrl;
    }
  }, []);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    const change = () => { setLarge(document.fullscreenElement === padRef.current); finishStroke(); };
    const outside = (event: globalThis.PointerEvent) => {
      if (pageMenuRef.current && !pageMenuRef.current.contains(event.target as Node)) pageMenuRef.current.open = false;
    };
    document.addEventListener("fullscreenchange", change);
    document.addEventListener("pointerdown", outside);
    return () => { document.removeEventListener("fullscreenchange", change); document.removeEventListener("pointerdown", outside); };
  }, []);

  function redrawCanvas() {
    if (canvasRef.current) { const page = pages.current[currentPage.current]; paintPage(canvasRef.current, page.strokes, page.imageUrl ? backgrounds.current.get(page.id) : undefined); }
  }

  function finishStroke() {
    const pointer = activePointer.current;
    activePointer.current = null;
    if (pointer && canvasRef.current?.hasPointerCapture(pointer.id)) {
      canvasRef.current.releasePointerCapture(pointer.id);
    }
    if (pointer?.changed) { redrawCanvas(); markDirty(); updateHistoryButtons(); }
  }

  function copyEdit(): NotebookEdit {
    // Completed strokes are immutable; share point arrays instead of copying
    // every coordinate on each edit. The next stroke is always a new object.
    return {pages: pages.current.map(page => ({...page, strokes: [...page.strokes]})), currentPage: currentPage.current};
  }

  function updateHistoryButtons() {
    if (history.current.past.length > 50) history.current.past.shift();
    if (history.current.future.length > 50) history.current.future.shift();
    setCanUndo(history.current.past.length > 0 || pages.current[currentPage.current].strokes.length > 0);
    setCanRedo(history.current.future.length > 0);
  }

  function rememberEdit() {
    history.current.past.push(copyEdit());
    if (history.current.past.length > 50) history.current.past.shift();
    history.current.future = [];
    updateHistoryButtons();
  }

  function refreshPage() {
    const page = pages.current[currentPage.current];
    setPageIndex(currentPage.current); setPageCount(pages.current.length);
    setStrokeCount(page.strokes.length); setHasDiagram(page.hasDiagram);
    setError(""); redrawCanvas(); restoreScroll(); updateHistoryButtons();
  }

  function closePageMenu() { if (pageMenuRef.current) pageMenuRef.current.open = false; }

  function undoEdit() {
    if (locked || activePointer.current || !canUndo) return;
    saveScroll();
    history.current.future.push(copyEdit());
    const previous = history.current.past.pop();
    if (previous) {
      pages.current = previous.pages.map(page => ({...page, strokes: [...page.strokes]}));
      currentPage.current = previous.currentPage;
    } else pages.current[currentPage.current].strokes.pop(); // Existing browser drafts.
    refreshPage(); markDirty(); setEditNotice("되돌렸어요. 다시 실행할 수 있어요.");
  }

  function redoEdit() {
    if (locked || activePointer.current || !history.current.future.length) return;
    saveScroll(); history.current.past.push(copyEdit());
    const next = history.current.future.pop()!;
    pages.current = next.pages.map(page => ({...page, strokes: [...page.strokes]}));
    currentPage.current = next.currentPage;
    refreshPage(); markDirty(); setEditNotice("다시 실행했어요.");
  }

  async function toggleLarge() {
    finishStroke(); closePageMenu();
    try {
      if (document.fullscreenElement === padRef.current) await document.exitFullscreen();
      else await padRef.current?.requestFullscreen();
    } catch { setError("화면을 크게 열지 못했어요. 브라우저의 전체 화면 설정을 확인해 주세요."); }
  }

  async function toggleCollapsed() {
    if (collapseDisabled) return;
    finishStroke(); saveScroll(); closePageMenu();
    try {
      if (document.fullscreenElement === padRef.current) await document.exitFullscreen();
      onToggleCollapsed?.();
    } catch { setError("필기판을 접지 못했어요. 다시 시도해 주세요."); }
  }

  function chooseTool(value: typeof tool) { finishStroke(); setTool(value); setEditNotice(""); }

  function saveScroll() {
    const surface = surfaceRef.current;
    if (surface && surface.clientHeight > 0) pages.current[currentPage.current].scrollTop = surface.scrollTop;
  }

  function restoreScroll() {
    if (surfaceRef.current) surfaceRef.current.scrollTop = pages.current[currentPage.current].scrollTop;
  }

  function resizeCanvas() {
    const canvas = canvasRef.current;
    const width = canvas?.getBoundingClientRect().width ?? 0;
    if (!canvas || width <= 0) return;
    // 화면은 고해상도로 그리고, 인식용 이미지는 별도로 한 페이지씩 만든다.
    const nextWidth = Math.min(2000, Math.max(5, Math.ceil(width * (window.devicePixelRatio || 1) / 5) * 5));
    const nextHeight = nextWidth * PAGE_HEIGHT / PAGE_WIDTH;
    if (canvas.width === nextWidth && canvas.height === nextHeight) return;
    finishStroke();
    canvas.width = nextWidth;
    canvas.height = nextHeight;
    redrawCanvas();
  }

  useEffect(() => {
    const surface = surfaceRef.current;
    if (!surface) return;
    const observer = new ResizeObserver(resizeCanvas);
    observer.observe(surface);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (open && !collapsed) { resizeCanvas(); redrawCanvas(); restoreScroll(); }
  }, [open, collapsed]);

  function toggleOpen() {
    if (locked) return;
    finishStroke();
    if (open) saveScroll();
    setOpen(previous => !previous);
  }

  function showPage(index: number) {
    if (locked || index < 0 || index >= pages.current.length) return;
    saveScroll();
    finishStroke();
    currentPage.current = index;
    setPageIndex(index);
    setStrokeCount(pages.current[index].strokes.length);
    setHasDiagram(pages.current[index].hasDiagram);
    setError("");
    redrawCanvas();
    restoreScroll();
    updateHistoryButtons();
    closePageMenu();
  }

  function addPage() {
    if (locked || pages.current.length >= 5) return;
    finishStroke(); saveScroll(); rememberEdit();
    pages.current.push(newPage());
    setPageCount(pages.current.length);
    showPage(pages.current.length - 1);
    markDirty(); setEditNotice("새 페이지를 추가했어요.");
  }

  function clearPage() {
    if (locked) return;
    finishStroke(); saveScroll(); rememberEdit();
    pages.current[currentPage.current].strokes = [];
    delete pages.current[currentPage.current].imageUrl;
    // Keep loaded originals in memory so clearing a restored PNG is reversible.
    pages.current[currentPage.current].hasDiagram = false;
    refreshPage(); closePageMenu(); markDirty(); setEditNotice("이 페이지를 비웠어요. 되돌리기로 복구할 수 있어요.");
  }

  function clearNotebook() {
    if (disabled || recognizing) return;
    finishStroke(); saveScroll(); rememberEdit();
    pages.current = [newPage()];
    currentPage.current = 0;
    refreshPage(); closePageMenu(); markDirty(); setEditNotice("모든 페이지를 비웠어요. 되돌리기로 복구할 수 있어요.");
  }

  function deletePage() {
    if (locked || pages.current.length <= 1) return;
    finishStroke(); saveScroll(); rememberEdit();
    pages.current.splice(currentPage.current, 1);
    currentPage.current = Math.min(currentPage.current, pages.current.length - 1);
    refreshPage(); closePageMenu(); markDirty(); setEditNotice("페이지를 삭제했어요. 되돌리기로 복구할 수 있어요.");
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape" && pageMenuRef.current?.open) {
      pageMenuRef.current.open = false; pageMenuRef.current.querySelector('summary')?.focus();
      event.preventDefault(); return;
    }
    if (!open || collapsed || locked || event.defaultPrevented || event.altKey ||
        !(event.ctrlKey || event.metaKey) || !["z", "y"].includes(event.key.toLowerCase()) || activePointer.current) return;
    if (event.target instanceof HTMLElement && event.target.closest(
      'input, textarea, select, [contenteditable]:not([contenteditable="false"]), math-field',
    )) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.shiftKey || event.key.toLowerCase() === "y") redoEdit(); else undoEdit();
  }

  function position(event: PointerEvent<HTMLCanvasElement>): Point {
    const rect = event.currentTarget.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(PAGE_WIDTH, (event.clientX - rect.left) * PAGE_WIDTH / rect.width)),
      y: Math.max(0, Math.min(PAGE_HEIGHT, (event.clientY - rect.top) * PAGE_HEIGHT / rect.height)),
    };
  }

  function eraseStroke(from: Point, to: Point, pointer: ActivePointer) {
    const page = pages.current[currentPage.current];
    const width = canvasRef.current?.getBoundingClientRect().width ?? PAGE_WIDTH;
    const hit = findStrokeHit(page.strokes, from, to, 7 * PAGE_WIDTH / width);
    if (hit < 0) {
      if (page.imageUrl && !pointer.changed)
        setEditNotice("이미지로 불러온 이전 필기는 획 정보가 없어요. 이 기기에 남아 있는 획만 지울 수 있어요.");
      return;
    }
    if (!pointer.changed) { rememberEdit(); pointer.changed = true; }
    // Removing the stroke object deletes the entire gesture, never a white patch.
    page.strokes.splice(hit, 1);
    setStrokeCount(page.strokes.length); setEditNotice(""); redrawCanvas();
  }

  function startDrawing(event: PointerEvent<HTMLCanvasElement>) {
    const penEraser = event.pointerType === "pen" && event.button === 5;
    if (locked || event.button !== 0 && !penEraser || activePointer.current) return;
    // 이동 모드의 손가락 제스처는 브라우저의 자연스러운 스크롤을 사용한다.
    if (tool === "scroll" && event.pointerType === "touch") return;
    if ((tool === "eraser" || penEraser) && !hasInk) return;
    const canvas = event.currentTarget;
    const context = canvas.getContext("2d");
    if (!context) return;
    event.preventDefault();
    canvas.focus({ preventScroll: true });
    canvas.setPointerCapture(event.pointerId);
    const point = position(event);
    activePointer.current = { id: event.pointerId, moving: tool === "scroll", erasing: tool === "eraser" || penEraser,
      changed: false, lastPoint: point, clientY: event.clientY,
      scrollTop: surfaceRef.current?.scrollTop ?? 0 };
    if (tool === "scroll") return;
    setError("");
    setEditNotice("");
    if (activePointer.current.erasing) { eraseStroke(point, point, activePointer.current); return; }
    rememberEdit(); activePointer.current.changed = true;
    const width = Math.min(90, 3 * PAGE_WIDTH / canvas.getBoundingClientRect().width);
    const strokes = pages.current[currentPage.current].strokes;
    const afterStepId = previousSteps.filter(s => !isInk(s) && (s.text.trim() || s.state === "uncertain")).at(-1)?.id ?? null;
    strokes.push({ points: [point], width, tool: "pen", afterStepId });
    setStrokeCount(strokes.length);
    context.setTransform(canvas.width / PAGE_WIDTH, 0, 0, canvas.height / PAGE_HEIGHT, 0, 0);
    context.strokeStyle = "#172554";
    context.fillStyle = context.strokeStyle;
    context.lineWidth = width;
    context.lineCap = "round";
    context.lineJoin = "round";
    context.beginPath();
    context.arc(point.x, point.y, width / 2, 0, Math.PI * 2);
    context.fill();
    context.beginPath();
    context.moveTo(point.x, point.y);
  }

  function draw(event: PointerEvent<HTMLCanvasElement>) {
    const pointer = activePointer.current;
    if (!pointer || pointer.id !== event.pointerId) return;
    if (locked) { finishStroke(); return; }
    if (pointer.moving) {
      if (surfaceRef.current) surfaceRef.current.scrollTop = pointer.scrollTop + pointer.clientY - event.clientY;
      return;
    }
    const context = event.currentTarget.getContext("2d");
    if (!context) return;
    const point = position(event);
    if (pointer.erasing) { eraseStroke(pointer.lastPoint, point, pointer); pointer.lastPoint = point; return; }
    pages.current[currentPage.current].strokes.at(-1)!.points.push(point);
    context.lineTo(point.x, point.y);
    context.stroke();
  }

  function stopDrawing(event: PointerEvent<HTMLCanvasElement>) {
    if (activePointer.current?.id === event.pointerId) finishStroke();
  }

  async function readNotebook(): Promise<NotebookReading | null> {
    if (!canvasRef.current || locked || request.current || activePointer.current) return null;
    const controller = new AbortController();
    request.current = controller;
    setRecognizing(true);
    setError("");
    onReading(true);
    const check = () => {
      controller.signal.throwIfAborted();
      if (identity.current.revision !== revision || identity.current.sessionId !== sessionId)
        throw new Error("풀이 상태가 바뀌었어요. 저장 상태를 확인한 뒤 다시 시도해 주세요.");
    };
    try {
      const ink: Step[] = [], notebook: NotebookPage[] = [], cache: InkPageCache[] = [];
      const order = new Map<string, string | null>();
      const conflicts: string[] = [], suggestions: Record<string,string> = {};
      for (const page of pages.current.filter(page => page.strokes.length || page.imageUrl)) {
        const background = page.imageUrl ? backgrounds.current.get(page.id) : undefined;
        if (page.imageUrl && !background) throw new Error("저장된 필기를 불러오는 중이에요. 잠시 후 다시 확인해 주세요.");
        const canvas = pageCanvas(page.strokes, background);
        const blob = await png(canvas);
        const hash = await digest(blob);
        const previous = initialNotebook?.pages.find(saved => saved.id === page.id);
        const baseline = inkCache.find(c => c.pageId === page.id);
        check();
        const read = await readInkPage({
          pageId: page.id, canvas, hash, hasDiagram: page.hasDiagram, previousSteps,
          cache: baseline, previousHash: previous?.sha256,
          previousCanvas: !baseline && background && page.imageUrl === previous?.image_url ? pageCanvas([], background) : undefined,
          recognize: async region => {
            const image = region === canvas ? blob : await png(region);
            const regionHash = region === canvas ? hash : await digest(image);
            const key = [sessionId, revision, page.id, page.hasDiagram, regionHash].join(":");
            check();
            const cached = retryCrops.current.get(key);
            if (cached) return cached;
            const bounded = new AbortController();
            const abort = () => bounded.abort();
            controller.signal.addEventListener("abort", abort, { once: true });
            const timer = window.setTimeout(abort, 135000);
            try {
              const file = new File([image], "handwriting.png", {type: "image/png"});
              const result = await tutorApi.workPhoto(sessionId, file, revision, bounded.signal, page.hasDiagram);
              check();
              if (result.image_sha256 && result.image_sha256 !== regionHash)
                throw new Error("요청한 필기와 인식 결과가 달라 이전 풀이를 유지했어요. 다시 확인해 주세요.");
              if (retryCrops.current.size >= 100) retryCrops.current.clear();
              retryCrops.current.set(key, result.lines);
              return result.lines;
            } catch (reason) {
              if (bounded.signal.aborted) throw new Error("필기 읽기가 지연됐어요. 이전 풀이를 유지했으니 다시 시도해 주세요.");
              throw reason;
            } finally {
              window.clearTimeout(timer);
              controller.signal.removeEventListener("abort", abort);
            }
          },
        });
        cache.push(read.cache);
        if (!read.cache.regions.length) continue;
        notebook.push({ id: page.id, sha256: hash, data_url: await pageData(blob), has_diagram: page.hasDiagram });
        ink.push(...read.steps);
        inkOrder(read.cache.regions, page.strokes).forEach((anchor, id) => order.set(id, anchor));
        conflicts.push(...read.conflicts);
        Object.assign(suggestions, read.suggestions);
        if (page.hasDiagram) ink.push({id:`ink-image-${page.id}`,text:`학생 필기 ${notebook.length}페이지의 도형·그래프`,state:"active"});
      }
      check();
      const steps = mergeInk(previousSteps, ink, order);
      if (steps.length > 100 || steps.reduce((sum,step)=>sum+step.text.length,0)>24000) throw new Error("풀이가 너무 길어요. 100줄 이내로 나누어 확인해 주세요.");
      return { steps, notebook, cache, conflicts, suggestions };
    } catch (reason) {
      if (controller.signal.aborted) return null;
      if (reason instanceof ApiError && reason.status === 401) { location.replace(loginUrl); return null; }
      setError(reason instanceof ApiError && typeof reason.detail === "string"
        ? reason.detail : reason instanceof Error ? reason.message : "필기를 읽지 못했어요. 다시 시도하거나 직접 입력해 주세요.");
      return null;
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setRecognizing(false);
        onReading(false);
      }
    }
  }

  return <div ref={padRef} className={recognizing ? "tutor-handwriting-pad is-reading" : "tutor-handwriting-pad"} onKeyDown={handleKeyDown}>
    {!expanded && <button type="button" className="solution-button is-secondary" disabled={locked}
      aria-expanded={open} onClick={toggleOpen}>{open ? "필기판 닫기" : "손글씨로 입력"}</button>}
    <div className="handwriting-content" hidden={!open}>
      <div className="handwriting-toolbar" role="group" aria-label="필기 도구">
        <div className="handwriting-modes">
          <button type="button" className="handwriting-tool" aria-label="펜" aria-pressed={tool === "pen"} disabled={locked || collapsed} onClick={() => chooseTool("pen")}><StudentIcon name="pen"/></button>
          <button type="button" className="handwriting-tool" aria-label="지우개" aria-pressed={tool === "eraser"} disabled={locked || collapsed} onClick={() => chooseTool("eraser")}><StudentIcon name="eraser"/></button>
          <button type="button" className="handwriting-tool" aria-label="필기 이동" aria-pressed={tool === "scroll"} disabled={locked || collapsed} onClick={() => chooseTool("scroll")} title="필기를 남기지 않고 위아래로 이동"><StudentIcon name="hand"/></button>
        </div>
        <div className="handwriting-history-tools">
          <button type="button" className="handwriting-tool" aria-label="마지막 작업 되돌리기" disabled={locked || collapsed || !canUndo} onClick={undoEdit} title="마지막 작업 되돌리기 (Ctrl+Z / ⌘Z)"><StudentIcon name="undo"/></button>
          <button type="button" className="handwriting-tool" aria-label="취소한 작업 다시 실행" disabled={locked || collapsed || !canRedo} onClick={redoEdit} title="취소한 작업 다시 실행 (Ctrl+Shift+Z / Ctrl+Y)"><StudentIcon name="redo"/></button>
        </div>
        <div className="handwriting-page-actions">
          {onToggleCollapsed && <button type="button" className="handwriting-tool handwriting-collapse" onClick={() => void toggleCollapsed()}
            aria-label={collapsed ? "필기 다시 열기" : "필기 접기"} title={collapsed ? "필기 다시 열기" : "필기 접기"}
            aria-expanded={!collapsed} aria-controls={`handwriting-sheet-${sessionId}`} disabled={collapseDisabled}>
            <StudentIcon name={collapsed ? "plus" : "minus"}/>
          </button>}
          {document.fullscreenEnabled && <button type="button" className="handwriting-tool" onClick={() => void toggleLarge()}
            disabled={collapsed} aria-label={large ? "필기판 원래 크기로" : "필기판 확대"}
            aria-pressed={large} title="필기판을 화면 가득 열기"><StudentIcon name="expand"/></button>}
          <span className="handwriting-page-label" aria-label={`현재 ${pageIndex + 1} / ${pageCount}페이지`}>{pageIndex + 1}페이지</span>
          <details className="handwriting-page-menu" ref={pageMenuRef}>
            <summary aria-label="페이지 관리" title="페이지 관리" aria-disabled={locked || collapsed}
              onClick={event => { if (locked || collapsed) event.preventDefault(); }}><StudentIcon name="chevron"/></summary>
            <div className="handwriting-page-options">
              <span className="handwriting-menu-note">최대 5페이지 · 삭제도 되돌릴 수 있어요</span>
              {pageCount > 1 && <label className="handwriting-page-picker">페이지 이동
                <select aria-label="필기 페이지 선택" value={pageIndex} disabled={locked || collapsed}
                  onChange={event => showPage(Number(event.target.value))}>
                  {Array.from({ length: pageCount }, (_, index) => <option key={index} value={index}>{index + 1} / {pageCount}페이지</option>)}
                </select>
              </label>}
              <button type="button" disabled={locked || pageCount >= 5} onClick={addPage}>+ 페이지 추가</button>
              <button type="button" disabled={locked || !hasInk} onClick={clearPage}>이 페이지 비우기</button>
              <button type="button" disabled={locked || pageCount === 1} onClick={deletePage}>이 페이지 삭제</button>
              {pageCount > 1 && <button type="button" className="handwriting-danger" disabled={locked} onClick={clearNotebook}>모든 페이지 비우기</button>}
            </div>
          </details>
        </div>
      </div>
      <div ref={surfaceRef} id={`handwriting-sheet-${sessionId}`} className="handwriting-viewport" hidden={collapsed} onScroll={() => { if (open) saveScroll(); }}>
        <canvas ref={canvasRef} width={PAGE_WIDTH} height={PAGE_HEIGHT} aria-label={`${pageIndex + 1}페이지 손글씨 필기판`} tabIndex={0}
          onPointerDown={startDrawing} onPointerMove={draw} onPointerUp={stopDrawing}
          onPointerCancel={stopDrawing} onLostPointerCapture={stopDrawing}
          style={{ touchAction: tool === "scroll" ? "pan-y" : "none", cursor: locked ? "not-allowed" : tool === "scroll" ? "grab" : tool === "eraser" ? "cell" : "crosshair" }} />
      </div>
      <div className="handwriting-footer" hidden={collapsed}>
        {/* <label className="handwriting-visual-toggle" title="현재 페이지에 직접 그린 도형·그래프가 있을 때 선택하세요"><input type="checkbox" checked={hasDiagram} disabled={locked}
          onChange={event => { rememberEdit(); pages.current[currentPage.current].hasDiagram = event.target.checked; setHasDiagram(event.target.checked); markDirty(); }} /> 직접 그린 도형·그래프도 확인</label> */}
        <span className="handwriting-save-state" role="status">{recognizing || checking ? "" : draftSaved ? "기기에 임시 저장됨" : initialNotebook ? "저장된 필기" : ""}</span>
      </div>
      {editNotice && !collapsed && <p className="handwriting-edit-notice" role="status">{editNotice}</p>}
      <div className="handwriting-actions" hidden={collapsed}>
        {!expanded && <button type="button" className="solution-button" disabled={locked || !hasInk}
          onClick={() => void readNotebook().then(value => { if(value) onRead?.(value.steps); })}>{recognizing ? "필기 인식 중…" : "필기 인식"}</button>}
      </div>
      {error && <p className="solution-error" role="alert" hidden={collapsed}>{error}</p>}
    </div>
  </div>;
});
