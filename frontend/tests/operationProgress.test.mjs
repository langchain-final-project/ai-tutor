import { test } from "node:test"
import assert from "node:assert/strict"
import { tutorOperation, waitNotice } from "../src/utils/operationProgress.ts"
import { photoHash, photoSteps } from "../src/utils/workPhoto.ts"

test("progress distinguishes review, hint, follow-up, question and answer", () => {
  const operations = [tutorOperation("submit"), tutorOperation("hint"), tutorOperation("more_help", "  "),
    tutorOperation("more_help", "왜요?"), tutorOperation("answer")]
  assert.equal(new Set(operations.map(o => o.label)).size, operations.length)
  assert.equal(operations[0].reply, false)
  assert.ok(operations.slice(1).every(o => o.reply))
  assert.match(operations[2].label, /힌트/)
  assert.match(operations[3].label, /답변/)
})

test("delay notices apply even without a stream", () => {
  assert.equal(waitNotice(9, "안내"), undefined)
  assert.equal(waitNotice(10, "안내"), "안내")
  assert.match(waitNotice(30), /오래/)
})

test("identical photo bytes retain line IDs, and distinct uploads cannot share IDs", async () => {
  const hash = await photoHash(new File(["first"], "a.png"))
  const duplicate = await photoHash(new File(["first"], "b.png"))
  const changed = await photoHash(new File(["second"], "a.png"))
  const lines = [{ text: "가", state: "active" }, { text: "가", state: "active" }]
  const steps = photoSteps({ lines }, hash)
  assert.equal(steps[0].id, "photo-" + hash.slice(0, 24) + "-0")
  assert.equal(steps[0].source, "photo")
  assert.notEqual(steps[0].id, steps[1].id)
  assert.deepEqual(steps, photoSteps({ lines, image_sha256: duplicate }))
  assert.notEqual(steps[0].id, photoSteps({ lines }, changed)[0].id)
  assert.throws(() => photoSteps({ lines, image_sha256: changed }, hash))
  assert.throws(() => photoSteps({ lines: [] }, hash))
})
