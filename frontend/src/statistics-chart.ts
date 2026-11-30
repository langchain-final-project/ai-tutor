export type StatisticsChartData = {
  type: "statistics_chart"; caption: string; x_label: string; y_label: string;
  class_boundaries: number[];
  series: { name: string; mark: "bars" | "line"; values: number[]; style?: string }[];
  zero_endpoints?: number[];
};
export type StemAndLeafData = {
  type: "stem_and_leaf"; caption: string; raw_values: number[];
  stem_place: number; leaf_place: number;
  key: { stem: number; leaf: number; value: number };
  rows: { stem: number; leaves: number[] }[];
};
export type StatisticsVisualData = StatisticsChartData | StemAndLeafData;

// Use class midpoints for polygons and class boundaries for histogram bars.
export function statisticsLayout(data: StatisticsChartData) {
  const edges = data.class_boundaries;
  const midpoints = edges.slice(1).map((right, i) => (edges[i] + right) / 2);
  const endpoints = data.zero_endpoints ?? [];
  const xMin = Math.min(edges[0], ...endpoints);
  const xMax = Math.max(edges[edges.length - 1], ...endpoints);
  const maxValue = Math.max(...data.series.flatMap(series => series.values));
  const rough = maxValue / 6;
  const magnitude = 10 ** Math.floor(Math.log10(rough || 1));
  const step = [1, 2, 5, 10].find(value => value * magnitude >= rough)! * magnitude;
  const yMax = Math.ceil(maxValue / step) * step || 1;
  return { xMin, xMax, yMax, step, series: data.series.map(series => ({
    ...series,
    bars: series.values.map((value, i) => ({ left: edges[i], right: edges[i + 1], value })),
    points: [
      ...(endpoints.length ? [{ x: endpoints[0], y: 0 }] : []),
      ...series.values.map((value, i) => ({ x: midpoints[i], y: value })),
      ...(endpoints.length ? [{ x: endpoints[endpoints.length - 1], y: 0 }] : []),
    ],
  })) };
}
