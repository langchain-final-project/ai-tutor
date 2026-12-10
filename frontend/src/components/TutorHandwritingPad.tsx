import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { ApiError } from "../auth";
import { tutorApi } from "../api/tutorSession";
import type { Step } from "../api/solutionFlow";
import "../tutor-handwriting-pad.css";

type Point = { x: number; y: number };
type Stroke = { points: Point[]; width: number };
type NotePage = { strokes: Stroke[]; scrollTop: number };
type ActivePointer = { id: number; moving: boolean; clientY: number; scrollTop: number };

// 화면 배율이 바뀌어도 저장 좌표와 페이지별 인식 이미지의 크기는 유지한다.
const PAGE_WIDTH = 1000;
const PAGE_HEIGHT = 1600;
const newPage = (): NotePage => ({ strokes: [], scrollTop: 0 });

function paintPage(canvas: HTMLCanvasElement, strokes: Stroke[]) {
  const context = canvas.getContext("2d");
  if (!context) return;
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.fillStyle = "#ffffff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.setTransform(canvas.width / PAGE_WIDTH, 0, 0, canvas.height / PAGE_HEIGHT, 0, 0);
  context.strokeStyle = "#172554";
  context.fillStyle = "#172554";
  context.lineCap = "round";
  context.lineJoin = "round";
  for (const stroke of strokes) {
    const first = stroke.points[0];
    if (!first) continue;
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
  loginUrl: string;
  disabled?: boolean;
  reviewing: boolean;
  onReading: (reading: boolean) => void;
  onRead: (steps: Step[]) => void;
};

export function TutorHandwritingPad({ sessionId, loginUrl, disabled = false, reviewing, onReading, onRead }: Props) {
  const surfaceRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const pages = useRef<NotePage[]>([newPage()]);
  const currentPage = useRef(0);
  const activePointer = useRef<ActivePointer | null>(null);
  const request = useRef<AbortController | null>(null);
  const [open, setOpen] = useState(false);
  const [pageIndex, setPageIndex] = useState(0);
  const [pageCount, setPageCount] = useState(1);
  const [moving, setMoving] = useState(false);
  const [strokeCount, setStrokeCount] = useState(0);
  const [recognizing, setRecognizing] = useState(false);
  const [error, setError] = useState("");

  const locked = disabled || recognizing || reviewing;
  const hasInk = strokeCount > 0;

  useEffect(() => () => request.current?.abort(), []);

  function redrawCanvas() {
    if (canvasRef.current) paintPage(canvasRef.current, pages.current[currentPage.current].strokes);
  }

  function finishStroke() {
    const pointer = activePointer.current;
    activePointer.current = null;
    if (pointer && canvasRef.current?.hasPointerCapture(pointer.id)) {
      canvasRef.current.releasePointerCapture(pointer.id);
    }
  }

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
    if (open) { resizeCanvas(); redrawCanvas(); restoreScroll(); }
  }, [open]);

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
    setError("");
    redrawCanvas();
    restoreScroll();
  }

  function addPage() {
    if (locked) return;
    pages.current.push(newPage());
    setPageCount(pages.current.length);
    showPage(pages.current.length - 1);
  }

  function clearPage() {
    if (locked) return;
    finishStroke();
    pages.current[currentPage.current].strokes = [];
    setStrokeCount(0);
    setError("");
    redrawCanvas();
  }

  function clearNotebook() {
    if (locked) return;
    finishStroke();
    pages.current = [newPage()];
    currentPage.current = 0;
    setPageIndex(0);
    setPageCount(1);
    setStrokeCount(0);
    setError("");
    redrawCanvas();
    restoreScroll();
  }

  function undoStroke() {
    const strokes = pages.current[currentPage.current].strokes;
    if (locked || activePointer.current || !strokes.length) return;
    strokes.pop();
    setStrokeCount(strokes.length);
    setError("");
    redrawCanvas();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (!open || locked || event.defaultPrevented || event.altKey || event.shiftKey ||
        !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "z" ||
        activePointer.current || !pages.current[currentPage.current].strokes.length) return;
    if (event.target instanceof HTMLElement && event.target.closest(
      'input, textarea, select, [contenteditable]:not([contenteditable="false"]), math-field',
    )) return;
    event.preventDefault();
    event.stopPropagation();
    undoStroke();
  }

  function position(event: PointerEvent<HTMLCanvasElement>): Point {
    const rect = event.currentTarget.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(PAGE_WIDTH, (event.clientX - rect.left) * PAGE_WIDTH / rect.width)),
      y: Math.max(0, Math.min(PAGE_HEIGHT, (event.clientY - rect.top) * PAGE_HEIGHT / rect.height)),
    };
  }

  function startDrawing(event: PointerEvent<HTMLCanvasElement>) {
    if (locked || event.button !== 0 || activePointer.current) return;
    // 이동 모드의 손가락 제스처는 브라우저의 자연스러운 스크롤을 사용한다.
    if (moving && event.pointerType === "touch") return;
    const canvas = event.currentTarget;
    const context = canvas.getContext("2d");
    if (!context) return;
    event.preventDefault();
    canvas.focus({ preventScroll: true });
    canvas.setPointerCapture(event.pointerId);
    activePointer.current = { id: event.pointerId, moving, clientY: event.clientY,
      scrollTop: surfaceRef.current?.scrollTop ?? 0 };
    if (moving) return;
    setError("");
    const point = position(event);
    const width = 3 * PAGE_WIDTH / canvas.getBoundingClientRect().width;
    const strokes = pages.current[currentPage.current].strokes;
    strokes.push({ points: [point], width });
    setStrokeCount(strokes.length);
    context.setTransform(canvas.width / PAGE_WIDTH, 0, 0, canvas.height / PAGE_HEIGHT, 0, 0);
    context.strokeStyle = "#172554";
    context.fillStyle = "#172554";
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
    pages.current[currentPage.current].strokes.at(-1)!.points.push(point);
    context.lineTo(point.x, point.y);
    context.stroke();
  }

  function stopDrawing(event: PointerEvent<HTMLCanvasElement>) {
    if (activePointer.current?.id === event.pointerId) finishStroke();
  }

  async function recognize() {
    if (!canvasRef.current || !hasInk || locked || request.current || activePointer.current) return;
    const controller = new AbortController();
    request.current = controller;
    setRecognizing(true);
    setError("");
    onReading(true);
    try {
      // 스크롤 위치와 다른 페이지에 관계없이 선택한 페이지 전체만 내보낸다.
      const output = document.createElement("canvas");
      output.width = PAGE_WIDTH;
      output.height = PAGE_HEIGHT;
      paintPage(output, pages.current[currentPage.current].strokes);
      const blob = await new Promise<Blob>((resolve, reject) => {
        output.toBlob(value => value ? resolve(value) : reject(new Error("필기 이미지를 만들지 못했어요.")), "image/png");
      });
      if (controller.signal.aborted) return;
      const file = new File([blob], `handwriting-page-${pageIndex + 1}.png`, { type: "image/png" });
      const result = await tutorApi.workPhoto(sessionId, file, controller.signal);
      if (controller.signal.aborted) return;
      onRead(result.lines.map(line => ({ ...line, id: crypto.randomUUID() })));
    } catch (reason) {
      if (controller.signal.aborted) return;
      if (reason instanceof ApiError && reason.status === 401) { location.replace(loginUrl); return; }
      setError(reason instanceof ApiError && typeof reason.detail === "string"
        ? reason.detail : "필기를 읽지 못했어요. 다시 시도하거나 직접 입력해 주세요.");
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setRecognizing(false);
        onReading(false);
      }
    }
  }

  return <div className="tutor-handwriting-pad" onKeyDown={handleKeyDown}>
    <button type="button" className="solution-button is-secondary" disabled={locked}
      aria-expanded={open} onClick={toggleOpen}>{open ? "필기판 닫기" : "손글씨로 입력"}</button>
    <div hidden={!open}>
      <div className="handwriting-toolbar">
        <label className="handwriting-page-picker">페이지
          <select aria-label="필기 페이지 선택" value={pageIndex} disabled={locked}
            onChange={event => showPage(Number(event.target.value))}>
            {Array.from({ length: pageCount }, (_, index) => <option key={index} value={index}>{index + 1} / {pageCount}페이지</option>)}
          </select>
        </label>
        <button type="button" className="solution-button is-secondary" disabled={locked} onClick={addPage}>+ 페이지 추가</button>
        <div className="handwriting-modes" role="group" aria-label="필기판 사용 모드">
          <button type="button" className="solution-button is-secondary" aria-pressed={!moving} disabled={locked}
            onClick={() => { finishStroke(); setMoving(false); }}>필기</button>
          <button type="button" className="solution-button is-secondary" aria-pressed={moving} disabled={locked}
            onClick={() => { finishStroke(); setMoving(true); }}>이동</button>
        </div>
      </div>
      <p className="solution-help handwriting-help">이동 모드에서 아래로 스크롤해 이어 쓰세요. 인식은 선택한 페이지 전체에만 적용됩니다.</p>
      <div ref={surfaceRef} className="handwriting-viewport" onScroll={() => { if (open) saveScroll(); }}>
        <canvas ref={canvasRef} width={PAGE_WIDTH} height={PAGE_HEIGHT} aria-label={`${pageIndex + 1}페이지 손글씨 필기판`} tabIndex={0}
          onPointerDown={startDrawing} onPointerMove={draw} onPointerUp={stopDrawing}
          onPointerCancel={stopDrawing} onLostPointerCapture={stopDrawing}
          style={{ touchAction: moving ? "pan-y" : "none", cursor: locked ? "not-allowed" : moving ? "grab" : "crosshair" }} />
      </div>
      <div className="handwriting-actions">
        <button type="button" className="solution-button is-secondary" disabled={locked || !hasInk}
          onClick={undoStroke} title="마지막 한 획 취소 (Ctrl+Z / ⌘Z)">한 획 되돌리기</button>
        <button type="button" className="solution-button is-secondary" disabled={locked || !hasInk} onClick={clearPage}>이 페이지 지우기</button>
        {pageCount > 1 && <button type="button" className="solution-button is-secondary" disabled={locked} onClick={clearNotebook}>모든 페이지 지우기</button>}
        <button type="button" className="solution-button" disabled={locked || !hasInk}
          onClick={() => void recognize()}>{recognizing ? `${pageIndex + 1}페이지 인식 중…` : `현재 페이지 인식 (${pageIndex + 1})`}</button>
      </div>
      {recognizing && <p className="solution-help" role="status">{pageIndex + 1}페이지의 손글씨를 읽고 있어요. 잠시 기다려 주세요.</p>}
      {error && <p className="solution-error" role="alert">{error}</p>}
    </div>
  </div>;
}
