import assert from "node:assert/strict";
import { test } from "node:test";
import {
  constructionState, intersectionPositions, readConstructionActions, serializeConstruction,
} from "../src/construction-drawing.ts";

test("two compass circles produce reflected intersections at the correct distances", () => {
  const points = intersectionPositions(5, 4, 3);
  assert.equal(points.upper.x, points.lower.x);
  assert.equal(points.upper.y, -points.lower.y);
  for (const point of Object.values(points)) {
    assert.ok(Math.abs(Math.hypot(point.x, point.y) - 4) < 1e-12);
    assert.ok(Math.abs(Math.hypot(point.x - 5, point.y) - 3) < 1e-12);
  }
  assert.equal(intersectionPositions(5, 2, 2), null);
  assert.equal(intersectionPositions(5, 2, 3), null);
  assert.equal(intersectionPositions(2, 8, 5), null);
});

test("restoring construction keeps a non-AB base, two chosen arcs, the lower point, and joined edges", () => {
  const options = { lengths: { a: 3, b: 4, c: 5 } };
  const actions = [
    { kind: "base", length: "a" }, { kind: "arc", center: "C", length: "b" },
    { kind: "arc", center: "B", length: "c" }, { kind: "intersection", side: "lower" },
    { kind: "join", from: "C" }, { kind: "join", from: "B" },
  ];
  const saved = serializeConstruction(actions);
  const restored = readConstructionActions(JSON.parse(saved.slice("@drawing ".length)).actions);
  assert.deepEqual(restored, actions);
  const state = constructionState(restored, options);
  assert.deepEqual([state.left, state.right, state.third], ["B", "C", "A"]);
  assert.equal(state.selected, "lower");
  assert.equal(state.points.lower.y, -4);
  assert.deepEqual([...state.joins], ["C", "B"]);
  assert.equal(constructionState(restored.slice(0, 2), options).points, null);
  assert.equal(constructionState([], options), null);
  assert.equal(serializeConstruction([]), "");
  assert.deepEqual(readConstructionActions([{ kind: "intersection", side: "interior" }]), []);
});

test("the SAS candidate is on the copied ray and compass circle", () => {
  const options = { lengths: { c: 5, a: 3 }, angles: { B: 90 }, explanation: true };
  const actions = [
    { kind: "base", length: "c" }, { kind: "ray", from: "B", angle: "B", side: "lower" },
    { kind: "arc", center: "B", length: "a" },
  ];
  const serialized = serializeConstruction(actions, "반직선과 원의 교점");
  const restored = JSON.parse(serialized.slice("@drawing ".length));
  assert.equal(restored.reason, "반직선과 원의 교점");
  const state = constructionState(readConstructionActions(restored.actions), options);
  assert.ok(Math.abs(state.points.lower.x - 5) < 1e-12);
  assert.equal(state.points.lower.y, -3);
  assert.equal(state.points.upper, undefined);
});

test("the ASA board distinguishes opposite rays and finds the intersection of matching rays", () => {
  const options = { lengths: { c: 8 }, angles: { A: 60, B: 30 }, explanation: true };
  const actions = [
    { kind: "base", length: "c" }, { kind: "ray", from: "A", angle: "A", side: "upper" },
    { kind: "ray", from: "B", angle: "B", side: "upper" },
  ];
  const point = constructionState(actions, options).points.upper;
  assert.ok(Math.abs(point.x - 2) < 1e-12);
  assert.ok(Math.abs(point.y - 2 * Math.sqrt(3)) < 1e-12);
  assert.equal(constructionState([...actions.slice(0, -1), { ...actions[2], side: "lower" }], options).points, null);
});
