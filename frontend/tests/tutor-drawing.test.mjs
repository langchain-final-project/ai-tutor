import assert from "node:assert/strict";
import { test } from "node:test";
import {
  coordinateNumber, curvePreview, drawingSummary, isDrawingStep, pointInSvg, readDrawing, serializeDrawing, snapCoordinate,
} from "../src/tutor-drawing.ts";

const setup = (kind, labels) => ({ kind, labels, x_min: -5, x_max: 5, y_min: -5, y_max: 5 });

test("graph clicks account for the SVG offset and scale", () => {
  const toLocal = (x, y) => ({ x: (x - 10) / 2, y: (y - 20) / 2 });
  const svg = {
    getScreenCTM: () => ({ inverse: () => toLocal }),
    createSVGPoint: () => ({ matrixTransform(transform) { return transform(this.x, this.y); } }),
  };
  const click = { currentTarget: svg, clientX: 28, clientY: 52 };
  assert.deepEqual(pointInSvg(click), { x: 9, y: 16 });
  assert.equal(pointInSvg({ ...click, currentTarget: { getScreenCTM: () => null } }), null);
});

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

test("a curve preserves point slots and the learner's selected break", () => {
  const drawing = setup("curve");
  const draft = readDrawing(drawing, "");
  draft.positions[3] = ["3", "-2"];
  draft.connection = "separated";
  draft.breakX = "1/2";
  const saved = serializeDrawing(drawing, draft);
  assert.equal(saved, '@drawing {"points":[null,null,null,["3","-2"]],"connection":"separated","break_x":"1/2"}');
  assert.deepEqual(readDrawing(drawing, saved), draft);
  assert.equal(drawingSummary(saved), "그래프 답안 · 점 4 (3, -2) · x=1/2에서 분리");
});

test("the ASA construction history keeps both copied angles and the student's reason", () => {
  const actions = [
    { kind: "base", length: "c" }, { kind: "ray", from: "A", angle: "A", side: "upper" },
    { kind: "ray", from: "B", angle: "B", side: "upper" }, { kind: "intersection", side: "upper" },
  ];
  const text = `@drawing ${JSON.stringify({ actions, reason: "두 반직선의 교점" })}`;
  assert.equal(drawingSummary(text), "작도 답안 · 기준 선분 c → A에 ∠A 옮기기 → B에 ∠B 옮기기 → 교점 선택 · 근거 두 반직선의 교점");
});

test("preview draws only the branches and coordinates the learner supplied", () => {
  const drawing = setup("curve");
  const draft = readDrawing(drawing, "");
  const points = [{ x: -3, y: 2 }, { x: -2, y: 3 }, { x: 2, y: -3 }, { x: 3, y: -2 }];
  assert.deepEqual(curvePreview(points, draft, [-5, 5]), []);
  const [left, right] = curvePreview(points, { ...draft, connection: "separated", breakX: "0" }, [-5, 5]);
  assert.ok(left.every(point => point.x < 0) && right.every(point => point.x > 0));
  assert.ok(left.some(point => point.x === -3 && point.y === 2));
  const [continuous] = curvePreview([{ x: -2, y: 4 }, { x: 0, y: 0 }, { x: 2, y: 4 }],
    { ...draft, connection: "continuous" }, [-5, 5]);
  assert.ok(continuous.some(point => point.x === 0 && point.y === 0));
  assert.equal(continuous.at(-1).y, 25);
});
