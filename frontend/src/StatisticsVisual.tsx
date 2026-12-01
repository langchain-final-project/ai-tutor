import { useId } from "react";
import { statisticsLayout } from "./statistics-chart";
import type { StatisticsVisualData } from "./statistics-chart";

const colors = ["#2159a7", "#b84d22", "#30755c"];
const format = (value: number) => Number(value.toFixed(6)).toString();

export function StatisticsVisual({ visual }: { visual: StatisticsVisualData }) {
  const titleId = useId();
  if (visual.type === "stem_and_leaf") return <figure className="concept-figure concept-stem-leaf">
    <p className="concept-stem-key">읽는 법: {visual.key.stem} | {visual.key.leaf} → {visual.key.value}</p>
    <table aria-label={visual.caption}><thead><tr><th scope="col">줄기</th><th scope="col">잎</th></tr></thead>
      <tbody>{visual.rows.map(row => <tr key={row.stem}><th scope="row">{row.stem}</th>
        <td>{row.leaves.map((leaf, index) => <span key={index}>{leaf}</span>)}</td></tr>)}</tbody>
    </table><figcaption>{visual.caption}</figcaption>
  </figure>;
  const layout = statisticsLayout(visual);
  const x = (value: number) => 68 + (value - layout.xMin) / (layout.xMax - layout.xMin) * 420;
  const y = (value: number) => 300 - value / layout.yMax * 240;
  const yTicks = Array.from({ length: Math.round(layout.yMax / layout.step) + 1 }, (_, i) => i * layout.step);
  const xTicks = [...new Set([...visual.class_boundaries, ...(visual.zero_endpoints ?? [])])].sort((a,b)=>a-b);
  return <figure className="concept-figure concept-statistics-chart">
    <div className="concept-figure-viewport"><svg viewBox="0 0 540 370" role="img" aria-labelledby={titleId}>
      <title id={titleId}>{visual.caption}</title>
      <desc>{visual.series.map(series => `${series.name}: ${series.values.join(", ")}`).join("; ")}</desc>
      <g stroke="#e3eaf3">{yTicks.map(value => <line key={value} x1="68" y1={y(value)} x2="488" y2={y(value)} />)}</g>
      {layout.series.map((series,index) => <g key={index}>
        {series.mark === "bars" ? series.bars.map((bar,i) => <rect key={i} x={x(bar.left)} y={y(bar.value)}
          width={x(bar.right)-x(bar.left)} height={300-y(bar.value)} fill={colors[index % colors.length]} fillOpacity="0.22" stroke={colors[index % colors.length]} />)
          : <><polyline points={series.points.map(point=>`${x(point.x)},${y(point.y)}`).join(" ")}
              fill="none" stroke={colors[index % colors.length]} strokeWidth="2.5" strokeDasharray={series.style === "dotted" ? "3 5" : undefined} />
            {series.points.map((point,i)=><circle key={i} cx={x(point.x)} cy={y(point.y)} r="3" fill={colors[index % colors.length]} />)}</>}
      </g>)}
      <path d="M68 50 V300 H498" fill="none" stroke="#263b55" strokeWidth="1.5" />
      <g fill="#40546e" fontSize="13">{yTicks.map(value=><text key={value} x="58" y={y(value)+4} textAnchor="end">{format(value)}</text>)}
        {xTicks.map(value=><g key={value}><line x1={x(value)} y1="300" x2={x(value)} y2="305" stroke="#263b55" />
          <text x={x(value)} y="324" textAnchor="middle">{format(value)}</text></g>)}
        <text x="68" y="30">{visual.y_label}</text><text x="278" y="354" textAnchor="middle">{visual.x_label}</text>
      </g>
    </svg></div>
    <div className="concept-graph-legend">{visual.series.map((series,index)=><span key={index}>
      <i style={{ background: colors[index % colors.length], ...(series.style === "dotted" ? { background: "none", borderTop: `3px dotted ${colors[index % colors.length]}` } : {}) }} />{series.name} · {series.mark === "bars" ? "직사각형" : "꺾은선"}</span>)}</div>
    <figcaption>{visual.caption}</figcaption>
  </figure>;
}
