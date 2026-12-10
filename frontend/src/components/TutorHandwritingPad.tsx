import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { PointerEvent } from "react";
import { ApiError } from "../auth";
import { tutorApi } from "../api/tutorSession";
import type { Step } from "../api/solutionFlow";

type Point = { x: number; y: number };
type Props = {
  sessionId: number;
  revision: number;
  loginUrl: string;
  disabled: boolean;
  reviewing: boolean;
  onReading: (reading: boolean) => void;
  onRead: (steps: Step[]) => void;
};

const width = 1200;
const height = 600;
const padding = 30;

function mark(context: CanvasRenderingContext2D, start: Point, end?: Point) {
  context.strokeStyle = "#182c50";
  context.fillStyle = context.strokeStyle;
  context.lineWidth = 6;
  context.lineCap = "round";
  context.beginPath();
  if (!end) {
    context.arc(start.x, start.y, 3, 0, Math.PI * 2);
    context.fill();
    return;
  }
  context.moveTo(start.x, start.y);
  context.lineTo(end.x, end.y);
  context.stroke();
}

function redrawInk(context: CanvasRenderingContext2D, strokes: Point[][]) {
  for (const stroke of strokes) {
    mark(context, stroke[0]);
    for (let index = 1; index < stroke.length; index++) mark(context, stroke[index - 1], stroke[index]);
  }
}

function inkImage(strokes: Point[][]): Promise<Blob> {
  let left = width;
  let top = height;
  let right = 0;
  let bottom = 0;
  for (const stroke of strokes) {
    for (const point of stroke) {
      left = Math.min(left, Math.floor(point.x));
      top = Math.min(top, Math.floor(point.y));
      right = Math.max(right, Math.ceil(point.x));
      bottom = Math.max(bottom, Math.ceil(point.y));
    }
  }
  const image = document.createElement("canvas");
  image.width = right - left + 2 * padding;
  image.height = bottom - top + 2 * padding;
  const context = image.getContext("2d");
  if (!context) throw new Error("필기 이미지를 만들지 못했어요.");
  context.fillStyle = "white";
  context.fillRect(0, 0, image.width, image.height);
  context.translate(padding - left, padding - top);
  redrawInk(context, strokes);
  return new Promise((resolve, reject) => {
    image.toBlob(value => value ? resolve(value) : reject(new Error("필기 이미지를 만들지 못했어요.")), "image/png");
  });
}

export function TutorHandwritingPad({ sessionId, revision, loginUrl, disabled, reviewing, onReading, onRead }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const strokes = useRef<Point[][]>([]);
  const pointer = useRef<number | null>(null);
  const request = useRef<AbortController | null>(null);
  const currentRevision = useRef(revision);
  const [strokeCount, setStrokeCount] = useState(0);
  const [reading, setReading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const locked = disabled || reviewing || reading || saving;

  useLayoutEffect(() => { currentRevision.current = revision; }, [revision]);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    const surface = canvas.current;
    if (!surface || typeof ResizeObserver === "undefined") return;
    let previousDisplayWidth = 0;
    const observer = new ResizeObserver(([entry]) => {
      const displayWidth = entry.contentRect.width;
      // Hidden dialogs report zero width. Keep the logical strokes and last backing size.
      if (displayWidth <= 0) return;
      const pixels = Math.round(displayWidth * (window.devicePixelRatio || 1) / 2) * 2;
      const backingWidth = Math.max(width, Math.min(width * 2, pixels));
      if (displayWidth !== previousDisplayWidth || surface.width !== backingWidth) {
        const activePointer = pointer.current;
        pointer.current = null;
        if (activePointer !== null && surface.hasPointerCapture(activePointer)) {
          surface.releasePointerCapture(activePointer);
        }
      }
      previousDisplayWidth = displayWidth;
      if (surface.width === backingWidth) return;
      surface.width = backingWidth;
      surface.height = backingWidth * height / width;
      const context = surface.getContext("2d");
      if (!context) return;
      const scale = backingWidth / width;
      context.setTransform(scale, 0, 0, scale, 0, 0);
      redrawInk(context, strokes.current);
    });
    observer.observe(surface);
    return () => observer.disconnect();
  }, []);

  function position(event: PointerEvent<HTMLCanvasElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(width, (event.clientX - rect.left) * width / rect.width)),
      y: Math.max(0, Math.min(height, (event.clientY - rect.top) * height / rect.height)),
    };
  }

  function startStroke(event: PointerEvent<HTMLCanvasElement>) {
    if (locked || event.button !== 0 || pointer.current !== null) return;
    const context = event.currentTarget.getContext("2d");
    if (!context) return;
    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    event.currentTarget.setPointerCapture(event.pointerId);
    const point = position(event);
    pointer.current = event.pointerId;
    strokes.current.push([point]);
    setStrokeCount(strokes.current.length);
    setError("");
    mark(context, point);
  }

  function extendStroke(event: PointerEvent<HTMLCanvasElement>) {
    if (locked || pointer.current !== event.pointerId) return;
    const stroke = strokes.current.at(-1)!;
    const previous = stroke[stroke.length - 1];
    const next = position(event);
    if (Math.hypot(previous.x - next.x, previous.y - next.y) < 1) return;
    const context = event.currentTarget.getContext("2d");
    if (!context) return;
    stroke.push(next);
    mark(context, previous, next);
  }

  function finishStroke(event: PointerEvent<HTMLCanvasElement>) {
    if (pointer.current === event.pointerId) pointer.current = null;
  }

  function erase(all: boolean) {
    if (locked || pointer.current !== null || !strokes.current.length) return;
    if (all) strokes.current = [];
    else strokes.current.pop();
    const context = canvas.current?.getContext("2d");
    if (context) {
      context.clearRect(0, 0, width, height);
      redrawInk(context, strokes.current);
    }
    setStrokeCount(strokes.current.length);
    setError("");
  }

  async function recognize() {
    if (!canvas.current || locked || request.current || !strokes.current.length || pointer.current !== null) return;
    const controller = new AbortController();
    request.current = controller;
    setReading(true);
    setError("");
    onReading(true);
    try {
      const image = await inkImage(strokes.current);
      if (controller.signal.aborted) return;
      if (currentRevision.current !== revision) {
        setError("풀이 상태가 바뀌었어요. 필기를 다시 읽어 주세요.");
        return;
      }
      const file = new File([image], "handwriting.png", { type: "image/png" });
      const result = await tutorApi.workPhoto(sessionId, file, controller.signal);
      if (controller.signal.aborted) return;
      if (currentRevision.current !== revision) {
        setError("풀이 상태가 바뀌었어요. 필기를 다시 읽어 주세요.");
        return;
      }
      onRead(result.lines.map(line => ({ ...line, id: crypto.randomUUID() })));
    } catch (reason) {
      if (controller.signal.aborted) return;
      if (reason instanceof ApiError && reason.status === 401) {
        location.replace(loginUrl);
        return;
      }
      setError(reason instanceof ApiError && typeof reason.detail === "string"
        ? reason.detail : "필기를 읽지 못했어요. 다시 시도하거나 직접 입력해 주세요.");
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setReading(false);
        onReading(false);
      }
    }
  }

  async function savePng() {
    if (locked || !strokes.current.length || pointer.current !== null) return;
    setSaving(true);
    setError("");
    try {
      const image = await inkImage(strokes.current);
      const url = URL.createObjectURL(image);
      const link = document.createElement("a");
      link.href = url;
      link.download = "didgo-work.png";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setError("필기 PNG를 저장하지 못했어요.");
    } finally {
      setSaving(false);
    }
  }

  return <section aria-label="손글씨 필기판">
    <p className="q-caption">펜, 손가락 또는 마우스로 수식과 풀이를 쓴 뒤 ‘풀이 읽기’를 눌러 주세요.</p>
    <canvas ref={canvas} width={width} height={height} tabIndex={0} aria-label="손글씨 수식 필기판"
      onPointerDown={startStroke} onPointerMove={extendStroke} onPointerUp={finishStroke}
      onPointerCancel={finishStroke} onLostPointerCapture={finishStroke}
      onKeyDown={event => {
        if (!locked && (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "z") {
          event.preventDefault();
          erase(false);
        }
      }}
      className="q-handwriting-canvas" aria-disabled={locked} />
    <div className="q-actions">
      <button type="button" className="q-button" disabled={locked || !strokeCount} onClick={() => erase(false)}>한 획 되돌리기</button>
      <button type="button" className="q-button" disabled={locked || !strokeCount} onClick={() => erase(true)}>전체 지우기</button>
      <button type="button" className="q-button" disabled={locked || !strokeCount} onClick={() => void savePng()}>필기 PNG 저장</button>
      <button type="button" className="q-button is-yellow" disabled={locked || !strokeCount} onClick={() => void recognize()}>풀이 읽기</button>
    </div>
    {reading && <p className="q-caption" role="status">손글씨 풀이를 읽고 있어요.</p>}
    {error && <p className="q-dialog-error" role="alert">{error}</p>}
  </section>;
}
