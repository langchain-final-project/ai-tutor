import { useId } from "react";
import { DiagramText, MathText } from "./MathText";
import { sampleRelation } from "./concept-graph";
import type { ConceptVisualData } from "./concept-graph";

const colors = ["#2159a7", "#b84d22", "#30755c", "#7753a5"];
const ticks = (range: number[]) => Array.from({ length: Math.floor(range[1]) - Math.ceil(range[0]) + 1 }, (_, i) => Math.ceil(range[0]) + i);

export function ConceptVisual({ visual }: { visual: ConceptVisualData }) {
  const unique = useId();
  const arrowId = `arrow-${unique}`;
  const clipId = `plot-${unique}`;
  const titleId = `title-${unique}`;
  const line = visual.type === "number_line";
  const xRange = visual.x_range;
  const yRange = visual.y_range ?? [-1, 1];
  const height = line ? 120 : 380;
  const sx = (line ? 240 : 360) / (xRange[1] - xRange[0]);
  const sy = 280 / (yRange[1] - yRange[0]);
  const scaleX = !line && visual.equal_scale ? Math.min(sx, sy) : sx;
  const scaleY = visual.equal_scale ? Math.min(sx, sy) : sy;
  const plotWidth = (xRange[1] - xRange[0]) * scaleX;
  const plotHeight = (yRange[1] - yRange[0]) * scaleY;
  // Tall coordinate diagrams need less horizontal whitespace on a phone.
  const width = line ? 320 : Math.min(480, plotWidth + 120);
  const left = (width - plotWidth) / 2;
  const top = (height - plotHeight) / 2;
  const x = (value: number) => left + (value - xRange[0]) * scaleX;
  const y = (value: number) => line ? 60 : top + (yRange[1] - value) * scaleY;
  const showTicks = visual.show_numeric_ticks !== false && !visual.quadrant_labels;
  const description = (visual.points ?? []).map((point) => `${point.label ? `${point.label}: ` : ""}${line ? (point.coordinate_label ?? point.position) : `(${point.x}, ${point.y})`}`).join("; ");
  return <figure className="concept-figure">
    <div className="concept-figure-viewport">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-labelledby={titleId}>
        <title id={titleId}>{visual.caption}</title><desc>{description}</desc>
        <defs>
          <marker id={arrowId} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="#263b55" />
          </marker>
          <clipPath id={clipId}><rect x={left} y={top} width={plotWidth} height={plotHeight} /></clipPath>
        </defs>
        {!line && showTicks && <g stroke="#e8edf4" strokeWidth="1">
          {ticks(xRange).map((value) => <line key={`x${value}`} x1={x(value)} y1={y(yRange[0])} x2={x(value)} y2={y(yRange[1])} />)}
          {ticks(yRange).map((value) => <line key={`y${value}`} x1={x(xRange[0])} y1={y(value)} x2={x(xRange[1])} y2={y(value)} />)}
        </g>}
        <g stroke="#263b55" strokeWidth="1.6">
          <line x1={x(xRange[0]) - 8} y1={y(0)} x2={x(xRange[1]) + 14} y2={y(0)} markerEnd={`url(#${arrowId})`}
            markerStart={line && visual.arrow_directions?.includes("negative") ? `url(#${arrowId})` : undefined} />
          {!line && <line x1={x(0)} y1={y(yRange[0]) + 8} x2={x(0)} y2={y(yRange[1]) - 14} markerEnd={`url(#${arrowId})`} />}
        </g>
        {!line && <g fill="#263b55" fontSize="11"><text x={x(xRange[1]) + 22} y={y(0) + 4}>x</text><text x={x(0) + 8} y={y(yRange[1]) - 18}>y</text></g>}
        {showTicks && <g fill="#5b6c82" fontSize="9.5" textAnchor="middle">
          {ticks(xRange).filter((value) => value !== 0).map((value) => <g key={`x${value}`}>
            <line x1={x(value)} y1={y(0) - 4} x2={x(value)} y2={y(0) + 4} stroke="#5b6c82" />
            <text x={x(value)} y={y(0) + 20}>{value}</text>
          </g>)}
          {!line && ticks(yRange).filter((value) => value !== 0).map((value) => <text key={`y${value}`} x={x(0) - 15} y={y(value) + 4}>{value}</text>)}
        </g>}
        {visual.quadrant_labels && <g fill="#406184" textAnchor="middle" fontSize="18">
          {Object.entries(visual.quadrant_labels).map(([quadrant, label]) => {
            const right = quadrant === "1" || quadrant === "4";
            const upper = quadrant === "1" || quadrant === "2";
            const centerX = x(right ? xRange[1] / 2 : xRange[0] / 2);
            const centerY = y(upper ? yRange[1] / 2 : yRange[0] / 2);
            const split = label.indexOf(" ");
            return <text key={quadrant} x={centerX} y={centerY}>
              <tspan x={centerX}>{label.slice(0, split)}</tspan><tspan x={centerX} dy="22">{label.slice(split + 1)}</tspan>
            </text>;
          })}
        </g>}
        {!line && <g clipPath={`url(#${clipId})`} fill="none" strokeWidth="2.5">
          {visual.series?.flatMap((series, index) => sampleRelation(series, xRange, yRange).map((branch, branchIndex) =>
            <path key={`${index}-${branchIndex}`} stroke={colors[index % colors.length]}
              d={branch.map((point, i) => `${i ? "L" : "M"}${x(point.x).toFixed(2)},${y(point.y).toFixed(2)}`).join(" ")} />))}
        </g>}
        {(visual.points ?? []).map((point, index) => {
          const px = x(line ? (point.position ?? 0) : (point.x ?? 0));
          const py = y(point.y ?? 0);
          const origin = !line && point.x === 0 && point.y === 0;
          return <g key={index}>
            {!line && point.show_projections && <path d={`M${px},${y(0)} L${px},${py} L${x(0)},${py}`} fill="none" stroke="#718aa5" strokeDasharray="4 4" />}
            {!(line && visual.solution_ray && point.position === visual.solution_ray.from) && <circle cx={px} cy={py} r="3.5" fill="#263b55" />}
            {point.label && <DiagramText x={origin ? px - 8 : px + 6} y={origin ? py + 15 : py - 9} text={point.label} size={line ? 13 : 10.5} anchor={origin ? "end" : "start"} />}
            {line && point.coordinate_label && <DiagramText x={px} y={py + 21} text={point.coordinate_label} size={12} color={index % 2 ? "#b84d22" : "#2159a7"} />}
          </g>;
        })}
        {line && visual.solution_ray && <g stroke="#2159a7" strokeWidth="3">
          <line x1={x(visual.solution_ray.from)} y1="60"
            x2={x(visual.solution_ray.direction === "positive" ? xRange[1] : xRange[0])} y2="60" />
          <circle className="concept-solution-endpoint" cx={x(visual.solution_ray.from)} cy="60" r="5"
            fill={visual.solution_ray.include_endpoint ? "#2159a7" : "white"} />
        </g>}
      </svg>
    </div>
    {!!visual.series?.some((series) => series.label) && <div className="concept-graph-legend">
      {visual.series.map((series, index) => series.label && <span key={index}><i style={{ background: colors[index % colors.length] }} />{series.label}</span>)}
    </div>}
    <figcaption><MathText text={visual.caption} /></figcaption>
  </figure>;
}
