export type StatisticsDrawingOptions = {
  mode: "stem" | "table" | "histogram" | "polygon" | "relative_table" | "relative_polygon" | "situation" | "scatter" | "box";
  class_labels?: string[];
  box_groups?: string[];
  relative_total?: number;
  x_step?: number;
  y_step?: number;
  x_tick_start?: number;
  x_tick_step?: number;
  y_tick_start?: number;
  y_tick_step?: number;
  x_label?: string;
  y_label?: string;
};

export const statisticsRowLimit = 12;

export const statisticsFields = {
  stem: ["줄기", "잎"],
  table: ["계급", "도수"],
  relative_table: ["계급", "상대도수"],
  histogram: ["왼쪽 경계", "오른쪽 경계", "막대 높이"],
  polygon: ["가로 위치", "세로 위치"],
  relative_polygon: ["가로 위치", "상대도수"],
  situation: ["가로 위치", "세로 위치"],
  scatter: ["가로 위치", "세로 위치"],
  box: ["항목", "값"],
} as const;

export function fixedStatisticsRows(options: StatisticsDrawingOptions) {
  if (options.mode === "box") return options.class_labels ?? [];
  if (options.mode === "table" || options.mode === "relative_table") return [...(options.class_labels ?? []), "합계"];
  return null;
}

export function blankStatisticsRow(options: StatisticsDrawingOptions) {
  return statisticsFields[options.mode].map(() => "");
}

export function statisticsRows(options: StatisticsDrawingOptions, payload: unknown): string[][] {
  const columns = statisticsFields[options.mode].length;
  const rows = Array.isArray(payload) ? payload.slice(0, statisticsRowLimit).flatMap(row =>
    Array.isArray(row) && row.length === columns && row.every(cell => typeof cell === "string") ? [row] : []) : [];
  const labels = fixedStatisticsRows(options);
  if (labels) {
    const counts = new Map(rows.map(([label, count]) => [label, count]));
    return labels.map(label => [label, counts.get(label) ?? ""]);
  }
  return rows.length ? rows : [blankStatisticsRow(options)];
}

export function serializeStatisticsRows(options: StatisticsDrawingOptions, rows: string[][]) {
  const active = rows.map(row => row.map(cell => cell.trim()));
  const hasContent = active.some(row => (fixedStatisticsRows(options) ? row.slice(1) : row).some(Boolean));
  return hasContent ? `@drawing ${JSON.stringify({ rows: active })}` : "";
}
