import { test } from "node:test";
import assert from "node:assert/strict";
import { startTiming } from "../src/utils/clientTiming.ts";

function frames(t) {
  let clock = 0;
  let nextId = 0;
  const queue = new Map();
  t.mock.method(performance, "now", () => clock);
  const { requestAnimationFrame, cancelAnimationFrame } = globalThis;
  globalThis.requestAnimationFrame = callback => { queue.set(++nextId, callback); return nextId; };
  globalThis.cancelAnimationFrame = id => queue.delete(id);
  t.after(() => Object.assign(globalThis, { requestAnimationFrame, cancelAnimationFrame }));
  return ms => {
    clock += ms;
    const pending = [...queue.values()];
    queue.clear();
    pending.forEach(callback => callback(clock));
  };
}

test("OCR excludes time spent reviewing a quality warning and includes the result frame", t => {
  const tick = frames(t);
  const reports = [];
  const trace = startTiming("ocr", ms => reports.push(ms));
  tick(140); trace.step("upload");
  tick(10_000); trace.resume();
  tick(15); trace.step("prepare");
  tick(500); trace.step("ocr");
  tick(30); trace.step("fetch");
  tick(2); trace.afterCommit();
  tick(16);
  assert.deepEqual(reports, []);
  tick(16);
  assert.deepEqual(reports, [{ upload: 140, prepare: 15, ocr: 500, fetch: 30, render: 34, total: 719 }]);
});

test("handwriting and preparation precede the turn; abandoned or duplicate frames never report twice", t => {
  const tick = frames(t);
  const reports = [];
  const trace = startTiming("submit", ms => reports.push(ms));
  tick(850); trace.step("handwriting");
  tick(25); trace.step("prepare");
  tick(40); trace.step("turn");
  const cancel = trace.afterCommit();
  tick(16); cancel(); tick(16);
  assert.deepEqual(reports, []);
  trace.afterCommit(); trace.afterCommit();
  tick(16); tick(16);
  assert.deepEqual(reports, [{ handwriting: 850, prepare: 25, turn: 40, render: 64, total: 979 }]);
});
