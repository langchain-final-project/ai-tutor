import assert from "node:assert/strict";
import { test } from "node:test";
import {
  coordinateNumber, drawingSummary, isDrawingStep, readDrawing, serializeDrawing, snapCoordinate,
} from "../src/tutor-drawing.ts";

const setup = (kind, labels) => ({ kind, labels, x_min: -5, x_max: 5, y_min: -5, y_max: 5 });

test("number-line labels and fractional positions survive a saved attempt", () => {
  const drawing = setup("number_line", ["A", "B"]);
  const draft = readDrawing(drawing, "");
  draft.positions = [["−1/3", ""], ["2.5", ""]];
  const saved = serializeDrawing(drawing, draft);
  assert.equal(saved, '@drawing {"points":{"A":"-1/3","B":"2.5"}}');
  assert.deepEqual(readDrawing(drawing, saved).positions, [["-1/3", ""], ["2.5", ""]]);
  assert.equal(drawingSummary(saved), "그래프 답안 · 점 A -1/3 · 점 B 2.5");
  assert.equal(snapCoordinate(-0.333, 6), "-1/3");
  assert.equal(snapCoordinate(0.999, 6), "1");
});

test("coordinate edits retain complete labeled points and omit an incomplete point", () => {
  const drawing = setup("coordinate_plane", ["A", "B"]);
  const draft = readDrawing(drawing, '@drawing {"points":{"B":["-2","4"]}}');
  draft.positions[0] = ["3", "-"];
  assert.equal(serializeDrawing(drawing, draft), '@drawing {"points":{"B":["-2","4"]}}');
  draft.positions[0][1] = "-1";
  assert.equal(serializeDrawing(drawing, draft), '@drawing {"points":{"A":["3","-1"],"B":["-2","4"]}}');
  assert.equal(coordinateNumber("1/0"), null);
});

test("a ray keeps an explicitly open endpoint distinct from an unset choice", () => {
  const drawing = setup("inequality_ray");
  const initial = readDrawing(drawing, "");
  assert.equal(serializeDrawing(drawing, initial), "");
  initial.positions[0][0] = "-2";
  initial.direction = "left";
  assert.equal(serializeDrawing(drawing, initial), '@drawing {"endpoint":"-2","direction":"left"}');
  initial.closed = false;
  const saved = serializeDrawing(drawing, initial);
  assert.equal(saved, '@drawing {"endpoint":"-2","closed":false,"direction":"left"}');
  assert.deepEqual(readDrawing(drawing, saved), initial);
  assert.equal(drawingSummary(saved), "수직선 답안 · 경계점 -2 · 경계점 제외 · 왼쪽");
});

test("a line serializes as an ordered pair of chosen points and invalid markers stay visible", () => {
  const drawing = setup("straight_line");
  const saved = '@drawing {"points":[["0","-1"],["2","3"]]}';
  assert.equal(serializeDrawing(drawing, readDrawing(drawing, saved)), saved);
  assert.equal(isDrawingStep("@drawing incomplete"), false);
  assert.equal(isDrawingStep("y=2x-1"), false);
  assert.equal(drawingSummary("@drawing incomplete"), null);
});
