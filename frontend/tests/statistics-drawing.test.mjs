import assert from "node:assert/strict";
import { test } from "node:test";
import { serializeStatisticsRows, statisticsRows } from "../src/statistics-drawing.ts";
import { drawingSummary, readDrawingPayload } from "../src/tutor-drawing.ts";

test("frequency table restores class labels and distinguishes an entered zero from a blank", () => {
  const options = { mode: "table", class_labels: ["10~20", "20~30"] };
  const empty = statisticsRows(options, null);
  assert.equal(serializeStatisticsRows(options, empty), "");
  empty[1][1] = "0";
  const saved = serializeStatisticsRows(options, empty);
  assert.deepEqual(statisticsRows(options, readDrawingPayload(saved).rows), [["10~20", ""], ["20~30", "0"], ["합계", ""]]);
  assert.equal(drawingSummary(saved), "통계 답안 · 작성한 행 1개");
});

test("histogram restores incomplete bar entries without shifting existing rows", () => {
  const options = { mode: "histogram" };
  const rows = [["40", "50", ""], ["50", "60", "7"], ["60", "70", "0"]];
  const saved = serializeStatisticsRows(options, rows);
  assert.deepEqual(statisticsRows(options, readDrawingPayload(saved).rows), rows);
  assert.equal(drawingSummary(saved), "통계 답안 · 작성한 행 2개");
});

test("scatter points with the same x retain both observations across a saved attempt", () => {
  const options = { mode: "scatter" };
  const rows = [["2", "3"], ["2", "5"], ["-1", "0"]];
  const saved = serializeStatisticsRows(options, rows);
  assert.deepEqual(statisticsRows(options, readDrawingPayload(saved).rows), rows);
});

test("box plot restores five marked statistics including half values, with no total row", () => {
  const labels = ["최솟값", "제1사분위수", "중앙값", "제3사분위수", "최댓값"];
  const options = { mode: "box", class_labels: labels };
  const draft = statisticsRows(options, null);
  assert.deepEqual(draft, labels.map(label => [label, ""]));
  assert.equal(serializeStatisticsRows(options, draft), "");
  draft[1][1] = "2.5";
  const saved = serializeStatisticsRows(options, draft);
  assert.deepEqual(statisticsRows(options, readDrawingPayload(saved).rows), draft);
  assert.equal(drawingSummary(saved), "통계 답안 · 작성한 행 1개");
});

test("relative frequencies preserve fractions and percentages in both input boards", () => {
  const table = { mode: "relative_table", class_labels: ["10~20", "20~30"] };
  const tableRows = [["10~20", "1/3"], ["20~30", "2/3"], ["합계", "100%"]];
  const graph = { mode: "relative_polygon", relative_total: 12 };
  const graphRows = [["5", "0"], ["15", "4/12"], ["25", "8/12"], ["35", "0"]];
  for (const [options, rows] of [[table, tableRows], [graph, graphRows]]) {
    const saved = serializeStatisticsRows(options, rows);
    assert.deepEqual(statisticsRows(options, readDrawingPayload(saved).rows), rows);
  }
});

test("box comparisons keep separately entered group medians across a saved attempt", () => {
  const labels = ["최솟값", "제1사분위수", "중앙값", "제3사분위수", "최댓값"];
  const box_groups = ["A", "B"];
  const options = { mode: "box", box_groups, class_labels: box_groups.flatMap(group => labels.map(label => `${group} ${label}`)) };
  const rows = statisticsRows(options, null);
  rows[2][1] = "3/2";
  rows[7][1] = "2";
  const saved = serializeStatisticsRows(options, rows);
  assert.equal(rows.length, 10);
  assert.deepEqual(statisticsRows(options, readDrawingPayload(saved).rows), rows);
});
