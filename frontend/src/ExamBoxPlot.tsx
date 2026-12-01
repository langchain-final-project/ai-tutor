import { MathText } from "./MathText";

export type ExamBoxPlotData = {
  caption: string;
  minimum: number;
  maximum: number;
  step: number;
  rows: { name: string; summary: [number, number, number, number, number] }[];
};

export function ExamBoxPlot({ chart }: { chart: ExamBoxPlotData }) {
  const left = 75, right = 455, axisY = 70 + chart.rows.length * 80;
  const x = (v: number) => left + (v - chart.minimum) / (chart.maximum - chart.minimum) * (right - left);
  const ticks = Array.from({ length: Math.floor((chart.maximum - chart.minimum) / chart.step) + 1 }, (_, i) => chart.minimum + i * chart.step);
  return <figure className="concept-figure">
    <svg viewBox={`0 0 500 ${axisY + 50}`} role="img" aria-label={chart.caption}>
      {ticks.map(v => <g key={v}><line x1={x(v)} y1={35} x2={x(v)} y2={axisY} stroke="#e4eaf3" /><text x={x(v)} y={axisY + 19} textAnchor="middle" fontSize="12" fill="#526983">{v}</text></g>)}
      <line x1={left} y1={axisY} x2={right} y2={axisY} stroke="#263b55" />
      {chart.rows.map((row, i) => {
        const [min, q1, median, q3, max] = row.summary, y = 65 + i * 80;
        return <g key={row.name}>
          <text x={left - 15} y={y + 4} textAnchor="end" fontSize="13" fill="#263b55">{row.name}</text>
          <line x1={x(min)} y1={y} x2={x(max)} y2={y} stroke="#263b55" strokeWidth="1.7" />
          <path d={`M${x(min)},${y - 12}v24 M${x(max)},${y - 12}v24`} fill="none" stroke="#263b55" strokeWidth="1.7" />
          <rect x={x(q1)} y={y - 17} width={x(q3) - x(q1)} height={34} fill={i % 2 ? "#f6d277" : "#c4d8f0"} stroke="#476f9f" strokeWidth="1.7" />
          <line x1={x(median)} y1={y - 17} x2={x(median)} y2={y + 17} stroke="#263b55" strokeWidth="2" />
          {row.summary.map((v, j) => <text key={j} x={x(v)} y={y + 34} textAnchor="middle" fontSize="11" fill="#263b55">{v}</text>)}
        </g>;
      })}
    </svg>
    <figcaption><MathText text={chart.caption} /></figcaption>
  </figure>;
}
