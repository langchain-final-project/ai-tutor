import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { ApiError } from "../auth";
import { tutorApi } from "../api/tutorSession";
import type { Step } from "../api/solutionFlow";

type Point = { x: number; y: number };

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
  const pixelRatio = useRef(1);
  const drawingScale = useRef(1);
  const activePointer = useRef<number | null>(null);
  const strokes = useRef<Point[][]>([]);
  const [open, setOpen] = useState(false);
  const [strokeCount, setStrokeCount] = useState(0);
  const [recognizing, setRecognizing] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);

  const locked = disabled || recognizing || reviewing;
  const hasInk = strokeCount > 0;

  useEffect(() => {
    return () => request.current?.abort();
  }, []);

  function redrawCanvas() {
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;

    // 실제 화면 픽셀 전체를 지운 뒤, 저장된 획을 같은 가로·세로 비율로 그립니다.
    context.setTransform(1, 0, 0, 1, 0, 0);
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);

    const width = canvas.width / pixelRatio.current;
    const height = canvas.height / pixelRatio.current;
    let inkWidth = width;
    let inkHeight = height;
    for (const stroke of strokes.current) {
      for (const point of stroke) {
        inkWidth = Math.max(inkWidth, point.x + 2);
        inkHeight = Math.max(inkHeight, point.y + 2);
      }
    }
    drawingScale.current = pixelRatio.current * Math.min(width / inkWidth, height / inkHeight);
    context.setTransform(drawingScale.current, 0, 0, drawingScale.current, 0, 0);
    context.strokeStyle = "#172554";
    context.fillStyle = "#172554";
    context.lineWidth = 4;
    context.lineCap = "round";
    context.lineJoin = "round";

    for (const stroke of strokes.current) {
      const first = stroke[0];
      context.beginPath();
      context.arc(first.x, first.y, 2, 0, Math.PI * 2);
      context.fill();
      context.beginPath();
      context.moveTo(first.x, first.y);
      for (const point of stroke.slice(1)) context.lineTo(point.x, point.y);
      context.stroke();
    }
    context.beginPath();
  }

  function finishStroke() {
    const pointerId = activePointer.current;
    activePointer.current = null;
    const canvas = canvasRef.current;
    if (pointerId !== null && canvas?.hasPointerCapture(pointerId)) {
      canvas.releasePointerCapture(pointerId);
    }
  }

  function clearCanvas() {
    finishStroke();
    strokes.current = [];
    redrawCanvas();
    setStrokeCount(0);
    setError("");
  }

  function undoStroke() {
    if (locked || activePointer.current !== null || !strokes.current.length) return;

    strokes.current.pop();
    redrawCanvas();
    setStrokeCount(strokes.current.length);
    setError("");
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (
      !open || locked || event.defaultPrevented || event.altKey || event.shiftKey ||
      !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "z" ||
      activePointer.current !== null || !strokes.current.length
    ) return;

    // 텍스트 편집기의 기본 실행 취소는 가로채지 않습니다.
    if (event.target instanceof HTMLElement && event.target.closest(
      'input, textarea, select, [contenteditable]:not([contenteditable="false"]), math-field',
    )) return;

    event.preventDefault();
    event.stopPropagation();
    undoStroke();
  }

  useEffect(() => {
    const surface = surfaceRef.current;
    const canvas = canvasRef.current;
    if (!surface || !canvas) return;

    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      // 닫힌 필기판의 0 크기는 무시해 원본 필기와 되돌리기 기록을 유지합니다.
      if (width <= 0 || height <= 0) return;

      const ratio = window.devicePixelRatio || 1;
      const nextWidth = Math.max(1, Math.round(width * ratio));
      const nextHeight = Math.max(1, Math.round(height * ratio));
      if (canvas.width === nextWidth && canvas.height === nextHeight && pixelRatio.current === ratio) return;

      finishStroke();
      pixelRatio.current = ratio;
      canvas.width = nextWidth;
      canvas.height = nextHeight;
      redrawCanvas();
    });
    observer.observe(surface);
    return () => observer.disconnect();
  }, []);

  function position(event: PointerEvent<HTMLCanvasElement>) {
    const canvas = event.currentTarget;
    const rect = canvas.getBoundingClientRect();

    return {
      x: (event.clientX - rect.left) * canvas.width / rect.width / drawingScale.current,
      y: (event.clientY - rect.top) * canvas.height / rect.height / drawingScale.current,
    };
  }

  function startDrawing(event: PointerEvent<HTMLCanvasElement>) {
    if (locked || event.button !== 0 || activePointer.current !== null) {
      return;
    }

    const context = event.currentTarget.getContext("2d");
    if (!context) return;
    setError("");

    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    event.currentTarget.setPointerCapture(event.pointerId);
    activePointer.current = event.pointerId;

    const { x, y } = position(event);
    strokes.current.push([{ x, y }]);
    setStrokeCount(strokes.current.length);

    context.strokeStyle = "#172554";
    context.fillStyle = "#172554";
    context.lineWidth = 4;
    context.lineCap = "round";
    context.lineJoin = "round";

    // 클릭만 했을 때도 점을 남김.
    context.beginPath();
    context.arc(x, y, 2, 0, Math.PI * 2);
    context.fill();

    context.beginPath();
    context.moveTo(x, y);
  }

  function draw(event: PointerEvent<HTMLCanvasElement>) {
    if (activePointer.current !== event.pointerId) return;

    if (locked) {
      activePointer.current = null;
      return;
    }

    const context = event.currentTarget.getContext("2d");
    if (!context) return;

    const { x, y } = position(event);
    strokes.current[strokes.current.length - 1].push({ x, y });
    context.lineTo(x, y);
    context.stroke();
  }

  function stopDrawing(event: PointerEvent<HTMLCanvasElement>) {
    if (activePointer.current !== event.pointerId) return;

    finishStroke();
  }

  async function recognize() {
    const canvas = canvasRef.current;

    if (
      !canvas ||
      !hasInk ||
      locked ||
      request.current ||
      activePointer.current !== null
    ) {
      return;
    }

    const controller = new AbortController();
    request.current = controller;
    setRecognizing(true);
    setError("");
    onReading(true);

    try {
      // 필기판을 흰 배경의 PNG 이미지로
      const blob = await new Promise<Blob>((resolve, reject) => {
        canvas.toBlob((value) => {
          if (value) resolve(value);
          else reject(new Error("필기 이미지를 만들지 못했어요."));
        }, "image/png");
      });

      if (controller.signal.aborted) return;

      const file = new File([blob], "handwriting.png", {
        type: "image/png",
      });

      // 기존 풀이 사진 인식 API를 그대로 사용
      const result = await tutorApi.workPhoto(
        sessionId,
        file,
        controller.signal,
      );

      if (controller.signal.aborted) return;

      onRead(
        result.lines.map((line) => ({
          ...line,
          id: crypto.randomUUID(),
        })),
      );
    } catch (reason) {
      if (controller.signal.aborted) return;

      if (reason instanceof ApiError && reason.status === 401) {
        location.replace(loginUrl);
        return;
      }

      setError(
        reason instanceof ApiError && typeof reason.detail === "string"
          ? reason.detail
          : "필기를 읽지 못했어요. 다시 시도하거나 직접 입력해 주세요.",
      );
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setRecognizing(false);
        onReading(false);
      }
    }
  }

  return (
    <div className="tutor-handwriting-pad" onKeyDown={handleKeyDown}>
      <button
        type="button"
        className="solution-button is-secondary"
        disabled={locked}
        aria-expanded={open}
        onClick={() => setOpen((previous) => !previous)}
      >
        {open ? "필기판 닫기" : "손글씨로 입력"}
      </button>

      <div hidden={!open}>
        <p className="solution-help">
          마우스나 펜으로 수식을 쓴 뒤 ‘수식 인식’을 눌러 주세요.
          한 획을 되돌리려면 ‘한 획 되돌리기’ 또는 Ctrl+Z를 사용하세요.
          닫았다 열어도 필기는 유지됩니다. 새로고침하거나 다른 문제로 이동하면 지워집니다.
        </p>

        <div
          ref={surfaceRef}
          style={{
            width: "100%",
            height: "clamp(360px, 52vh, 640px)",
            boxSizing: "border-box",
            overflow: "hidden",
            border: "1px solid #cbd5e1",
            borderRadius: 12,
          }}
        >
          <canvas
            ref={canvasRef}
            aria-label="손글씨 수식 필기판"
            tabIndex={0}
            onPointerDown={startDrawing}
            onPointerMove={draw}
            onPointerUp={stopDrawing}
            onPointerCancel={stopDrawing}
            onLostPointerCapture={stopDrawing}
            style={{
              display: "block",
              width: "100%",
              height: "100%",
              background: "#ffffff",
              touchAction: "none",
              cursor: locked ? "not-allowed" : "crosshair",
            }}
          />
        </div>

        <div className="tutor-actions">
          <button
            type="button"
            className="solution-button is-secondary"
            disabled={locked || !hasInk}
            onClick={undoStroke}
            title="마지막 한 획 취소 (Ctrl+Z / ⌘Z)"
          >
            한 획 되돌리기
          </button>
          <button
            type="button"
            className="solution-button is-secondary"
            disabled={locked}
            onClick={clearCanvas}
          >
            전체 지우기
          </button>
          <button
            type="button"
            className="solution-button"
            disabled={locked || !hasInk}
            onClick={() => void recognize()}
          >
            {recognizing ? "수식 인식 중…" : "수식 인식"}
          </button>
        </div>

        {recognizing && (
          <p className="solution-help" role="status">
            손글씨를 읽고 있어요. 잠시 기다려 주세요.
          </p>
        )}
        {error && (
          <p className="solution-error" role="alert">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
