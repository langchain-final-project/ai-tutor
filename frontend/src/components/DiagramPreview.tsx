import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { Board, Point } from "jsxgraph";
import type { ConditionExtraction } from "../types/problemCondition";
import { buildDiagram, diagramBounds, functionValue } from "../visualization/diagramModel";
import "../visualization/diagram-preview.css";

type Props = { sourceText: string; extraction?: ConditionExtraction | null };

export function DiagramPreview({ sourceText, extraction }: Props) {
  const id = useId();
  const container = useRef<HTMLDivElement>(null);
  const board = useRef<Board | null>(null);
  const [includeExtracted, setIncludeExtracted] = useState(false);
  const [drawingError, setDrawingError] = useState(false);
  const diagram = useMemo(() => buildDiagram({ text: sourceText, extraction: includeExtracted ? extraction : null }), [sourceText, extraction, includeExtracted]);
  const ready = diagram.status === "ready";

  useEffect(() => {
    if (!ready || !container.current) return;
    let disposed = false;
    let release: (() => void) | undefined;
    setDrawingError(false);
    void import("jsxgraph").then(({ default: JXG }) => {
      if (disposed || !container.current) return;
      const bbox = diagramBounds(diagram);
      if (!bbox.every(Number.isFinite)) throw new Error("Invalid display bounds");
      const current = JXG.JSXGraph.initBoard(container.current, {
        boundingbox: bbox, keepaspectratio: true,
        axis: diagram.functions.length > 0 || diagram.points.some((p) => p.given),
        showCopyright: false, showNavigation: false, showInfobox: false,
        pan: { enabled: false }, zoom: { wheel: false, pinchHorizontal: false, pinchVertical: false, pinchSensitivity: 0 },
      });
      board.current = current;
      release = () => { JXG.JSXGraph.freeBoard(current); if (board.current === current) board.current = null; };
      const points = new Map<string, Point>();
      for (const point of diagram.points) points.set(point.name, current.create("point", [point.x, point.y], {
        name: point.name, fixed: true, size: 2, strokeColor: "#14274e", fillColor: "#14274e",
        highlight: false, showInfobox: false, label: { fontSize: 14, display: "internal" },
      }) as Point);
      for (const segment of diagram.segments) current.create("segment", [points.get(segment.from)!, points.get(segment.to)!], {
        fixed: true, strokeColor: "#365e96", strokeWidth: 2, highlight: false,
        name: segment.label ?? "", withLabel: !!segment.label, label: { display: "internal" },
      });
      for (const circle of diagram.circles) current.create("circle", [points.get(circle.center)!, circle.radius], {
        fixed: true, strokeColor: "#365e96", strokeWidth: 2, highlight: false,
      });
      for (const angle of diagram.rightAngles) current.create("angle", [points.get(angle.arms[0])!, points.get(angle.vertex)!, points.get(angle.arms[1])!], {
        fixed: true, name: "", withLabel: false, radius: "auto", orthoType: "square", fillOpacity: 0,
        strokeColor: "#365e96", highlight: false,
      });
      for (const fn of diagram.functions) {
        const ranges = fn.kind === "reciprocal" ? [[bbox[0], 0], [0, bbox[2]]] : [[bbox[0], bbox[2]]];
        for (const [from, to] of ranges) current.create("functiongraph", [(x: number) => functionValue(fn, x), from, to], {
          fixed: true, strokeColor: "#365e96", strokeWidth: 2, highlight: false,
        });
      }
      current.fullUpdate();
    }).catch(() => {
      release?.();
      release = undefined;
      if (!disposed) setDrawingError(true);
    });
    return () => { disposed = true; release?.(); };
  }, [diagram, ready]);

  const hasExtracted = extraction?.status === "completed" && !!extraction.conditions.length;
  return <section className="diagram-preview" aria-labelledby={`${id}-title`}>
    <h3 id={`${id}-title`}>조건으로 다시 그린 그림</h3>
    <p className="diagram-preview-help">현재 문제에 적힌 함수식·좌표·길이·각도만 사용해요. 원본 사진과 비교해 주세요. 그림 표시는 풀이의 정오 판정과 별개예요.</p>
    {hasExtracted && <label className="diagram-preview-toggle"><input type="checkbox" checked={includeExtracted}
      onChange={(event) => setIncludeExtracted(event.target.checked)} />사진에서 자동으로 읽은 조건도 포함하기 · 확인 전 정보</label>}
    {diagram.status === "conflict" ? <p className="diagram-preview-error" role="status">조건이 서로 맞지 않아 그림을 표시하지 않았어요.</p>
      : ready ? <>
        <div ref={container} className="diagram-preview-board jxgbox" role="img" aria-label="현재 조건으로 재구성한 도형 또는 함수 그래프" />
        {drawingError && <p className="diagram-preview-error" role="status">그림을 표시하지 못했어요. 원본 사진을 확인해 주세요.</p>}
        <div className="diagram-preview-controls" aria-label="그림 확대와 축소">
          <button type="button" onClick={() => board.current?.zoomIn()}>확대</button>
          <button type="button" onClick={() => board.current?.zoomOut()}>축소</button>
          <button type="button" onClick={() => board.current?.setBoundingBox(diagramBounds(diagram), true)}>전체 보기</button>
        </div>
        <ul className="diagram-preview-description">
          {diagram.points.filter((p) => p.given).map((p) => <li key={p.name}>{p.name}({p.x}, {p.y})</li>)}
          {diagram.functions.map((fn, index) => <li key={index}>{fn.label}</li>)}
          {diagram.segments.filter((s) => s.label).map((s) => <li key={`${s.from}-${s.to}`}>{s.from}{s.to} = {s.label}</li>)}
          {diagram.circles.map((c) => <li key={c.center}>중심 {c.center}, 반지름 {c.radius}</li>)}
        </ul>
        {diagram.constructed && <p className="diagram-preview-help">도형의 위치와 방향은 표시를 위해 정했어요. 새 좌표나 구하지 않은 변의 길이를 문제 조건·정답으로 추가하지 않아요.</p>}
      </> : <p className="diagram-preview-help">그릴 수 있는 조건이 부족하거나 지원하지 않는 표기예요. 현재는 점 좌표, 일차·이차 다항함수, 반비례 함수, 중심과 반지름이 있는 원, 세 변 또는 직각과 두 변이 주어진 삼각형을 지원해요.</p>}
    {!!diagram.issues.length && <ul className="diagram-preview-issues" aria-label="아직 표시하지 못한 조건">{diagram.issues.map((issue) => <li key={issue}>{issue}</li>)}</ul>}
  </section>;
}
