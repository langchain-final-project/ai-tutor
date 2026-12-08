export type BoxSummary = readonly [number, number, number, number, number];

export function BoxWhiskerMarks({ summary, x, y, fill, showValues = false }: {
  summary: BoxSummary; x: (value: number) => number; y: number; fill: string; showValues?: boolean;
}) {
  const [min, q1, median, q3, max] = summary;
  return <g stroke="#263b55" strokeWidth="1.7">
    <line x1={x(min)} y1={y} x2={x(max)} y2={y} />
    <path d={`M${x(min)},${y - 12}v24 M${x(max)},${y - 12}v24`} fill="none" />
    <rect x={x(q1)} y={y - 17} width={x(q3) - x(q1)} height={34} fill={fill} stroke="#476f9f" />
    <line x1={x(median)} y1={y - 17} x2={x(median)} y2={y + 17} strokeWidth="2" />
    {showValues && summary.map((value, index) => <text key={index} x={x(value)} y={y + 34}
      textAnchor="middle" fontSize="11" fill="#263b55" stroke="none">{value}</text>)}
  </g>;
}
