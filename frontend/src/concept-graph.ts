export type GraphPoint = { x: number; y: number };
export type GraphSeries = { relation: string; a?: number; b?: number; p?: number; q?: number; x?: number; label: string; excluded_x?: number[] };
export type ConceptVisualData = {
  type: string; caption: string; x_range: number[]; y_range?: number[];
  arrow_directions?: string[]; show_numeric_ticks?: boolean; equal_scale?: boolean;
  points?: { x?: number; y?: number; position?: number; label: string; coordinate_label?: string; show_projections?: boolean }[];
  series?: GraphSeries[]; quadrant_labels?: Record<string, string>;
  solution_ray?: { from: number; direction: "positive" | "negative"; include_endpoint: boolean };
};

// Return separate visible branches so an inverse graph never crosses x=0.
export function sampleRelation(series: GraphSeries, xRange: number[], yRange: number[], steps = 480): GraphPoint[][] {
  if (series.relation === "vertical_line") {
    const x = series.x;
    return x !== undefined && Number.isFinite(x) && x >= xRange[0] && x <= xRange[1]
      ? [[{ x, y: yRange[0] }, { x, y: yRange[1] }]] : [];
  }
  const branches: GraphPoint[][] = [];
  let branch: GraphPoint[] = [];
  const exclusions = series.relation === "inverse_proportion" ? [0, ...(series.excluded_x ?? [])] : (series.excluded_x ?? []);
  const flush = () => { if (branch.length > 1) branches.push(branch); branch = []; };
  for (let i = 0; i <= steps; i++) {
    const x = xRange[0] + (xRange[1] - xRange[0]) * i / steps;
    const previous = branch.at(-1);
    if (previous && exclusions.some((value) => previous.x < value && x >= value)) flush();
    if (exclusions.some((value) => Math.abs(x - value) < 1e-10)) { flush(); continue; }
    const y = series.relation === "inverse_proportion" ? (series.a ?? 0) / x
      : series.relation === "quadratic" ? (series.a ?? 0) * (x - (series.p ?? 0)) ** 2 + (series.q ?? 0)
      : (series.a ?? 0) * x + (series.relation === "linear" ? (series.b ?? 0) : 0);
    if (!Number.isFinite(y) || y < yRange[0] || y > yRange[1]) { flush(); continue; }
    branch.push({ x, y });
  }
  flush();
  return branches;
}
