const { test } = require("node:test")
const assert = require("node:assert/strict")
const fs = require("node:fs")
const path = require("node:path")
const ts = require("typescript")

// 테스트에서는 실제 TypeScript 모듈을 메모리에서 컴파일합니다.
const modules = new Map()
function load(relative) {
  const file = path.resolve(__dirname, "../src", relative)
  if (modules.has(file)) return modules.get(file)
  const result = { exports: {} }
  modules.set(file, result.exports)
  const code = ts.transpileModule(fs.readFileSync(file, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const localRequire = (name) => name.startsWith(".")
    ? load(path.relative(path.resolve(__dirname, "../src"), path.resolve(path.dirname(file), `${name}.ts`)))
    : require(name)
  new Function("exports", "require", "module", code)(result.exports, localRequire, result)
  return result.exports
}

const { readEventStream, connectOcrStream } = load("api/ocrStream.ts")
const { initialOcrProgress, updateOcrProgress, completeMathPrefix, studentOcrPreviewText } = load("utils/ocrProgress.ts")
const { recognizeSubmission, createReviewProblem, serializeReviewContent } = load("api/problemOcr.ts")
const katex = require("katex")
const encoder = new TextEncoder()

test('LaTeX table inside recognized content stays a table and round-trips untouched',()=>{
  const text=String.raw`본문과 수식 \frac{1}{2}
[표]
\begin{tabular}{|c|c|}
\hline
기록 & 도수 \\
\hline
16 ~ 18 & 12 \\
\hline
합계 & [빈칸] \\
\end{tabular}
마지막 문장`;
  const review=createReviewProblem({id:125,latest_input:{content_text:text}});
  const parts=review.draft.flatMap(b=>b.parts??[]);
  assert.equal(parts.filter(p=>p.kind==='table').length,1);
  assert.ok(!parts.some(p=>p.kind==='math' && /tabular|hline/.test(p.latex)));
  assert.equal(serializeReviewContent(review.draft),text);
  const table=parts.find(p=>p.kind==='table'); table.text=table.text.replace('16 ~ 18','14 ~ 18');
  assert.ok(serializeReviewContent(review.draft).includes('14 ~ 18'));
  assert.equal(serializeReviewContent(review.original),text);
});
const region = { coordinate_space: "exif_transposed", image_size: [100, 100], bbox: [0, 0, 100, 100] }

function frame(id, event, data) {
  return `id: ${id}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`
}
function stream(chunks) {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk)
      controller.close()
    },
  })
}
function sse(body) {
  return new Response(body, { headers: { "Content-Type": "text/event-stream" } })
}
function job(status = "running") {
  return { id: "job-1", status, selected_region: region, error_message: null }
}
function json(value) {
  return Response.json(value)
}
function mockFetch(t, implementation) {
  const original = global.fetch
  const window = global.window
  global.fetch = implementation
  global.window = globalThis
  t.after(() => { global.fetch = original; global.window = window })
}

test("SSE handles split UTF-8, CRLF, comments and multi-line data", async () => {
  const raw = ': heartbeat\r\nretry: 1000\r\n\r\nid: 12\r\nevent: delta\r\ndata: {"text":\r\ndata: "한글"}\r\n\r\n'
  const bytes = encoder.encode(raw)
  const events = []
  await readEventStream(stream([...bytes].map((byte) => Uint8Array.of(byte))), (event) => { events.push(event) })
  assert.equal(events.length, 1)
  assert.equal(events[0].id, "12")
  assert.deepEqual(JSON.parse(events[0].data), { text: "한글" })
})

test("SSE discards an unterminated frame and can stop at a terminal event", async () => {
  const events = []
  await readEventStream(stream([frame(1, "completed", {}), frame(2, "delta", { text: "ignored" })]), (event) => {
    events.push(event)
    return false
  })
  assert.equal(events.length, 1)
  await readEventStream(stream(['id: 3\nevent: delta\ndata: {"text":"unfinished"}']), (event) => { events.push(event) })
  assert.equal(events.length, 1)
})

test("retry text replaces the first attempt and auxiliary deltas stay out of the preview", () => {
  let progress = updateOcrProgress(initialOcrProgress(), "delta", { region_id: "problem", text: "첫 결과", attempt: 1 })
  progress = updateOcrProgress(progress, "delta", { region_id: "auto-formula", text: "보조 수식", attempt: 1 })
  assert.equal(progress.text, "첫 결과")
  progress = updateOcrProgress(progress, "stage", { stage: "retry", attempt: 2 })
  assert.equal(progress.text, "")
  progress = updateOcrProgress(progress, "delta", { region_id: "problem", text: "두 번째 결과", attempt: 2 })
  assert.equal(progress.text, "두 번째 결과")
})

test("incomplete formulas are buffered without exposing partial LaTeX", () => {
  const slash = String.fromCharCode(92)
  for (const value of ["앞 " + slash, "앞 " + slash + "(" + slash + "frac{1", "앞 $$x+", "앞 $x+", "앞 " + slash + "frac{1}{", "앞 x^{"]) {
    assert.equal(completeMathPrefix(value), "앞 ")
  }
  for (const value of ["앞 " + slash + "(" + slash + "frac{1}{2}" + slash + ") 뒤", "$$x^2$$", slash + "frac{1+" + slash + "sqrt{x}}{2}", "가격 100" + slash + "$"]) {
    assert.equal(completeMathPrefix(value), value)
  }
})

test("student preview hides internal visual and unreadable sections without changing raw progress", () => {
  const raw = "[본문과 선택지]\n길이를 구하여라. $x=3$\n[표]\n없음\n[그림에 표시된 정보]\nAB=6\n[판독 불가]\n점 이름 확인 필요"
  const progress = updateOcrProgress(initialOcrProgress(), "delta", { text: raw, region_id: "problem" })
  assert.equal(studentOcrPreviewText(progress.text), "길이를 구하여라. $x=3$")
  assert.equal(progress.text, raw)
  assert.equal(studentOcrPreviewText("[본문과 선택지]\n본문\n[그림에서 읽은 조건]\n각도\n[판독불가]\n미확정"), "본문")
})

test("student preview keeps populated tables and suppresses empty table placeholders", () => {
  const table = "| 점수 | 도수 |\n| 10 | 3 |"
  assert.equal(studentOcrPreviewText(`[본문과 선택지]\n평균을 구하여라.\n[표]\n${table}\n[판독 불가]\n없음`), `평균을 구하여라.\n\n[표]\n${table}`)
  for (const value of ["", "없", "없음", "해당", "해당 없음.", "**없음**", "표가 없습니다.", "-"]) {
    assert.equal(studentOcrPreviewText(`[본문과 선택지]\n본문\n[표]\n${value}`), "본문")
  }
})

test("split section headings do not leak diagnostics while streaming", () => {
  const raw = "[본문과 선택지]\n본문\n[그림에서 읽은 조건]\nAB=6\n[판독불가]\n확인 필요"
  for (let length = 1; length <= raw.length; length++) {
    const visible = studentOcrPreviewText(raw.slice(0, length))
    assert.ok(!visible.includes("AB=6") && !visible.includes("확인 필요"))
    assert.ok(!visible.includes("[그림") && !visible.includes("[판독"))
  }
})

test("partial text arrives before completion, but the saved server result wins", async (t) => {
  let controller
  let received
  let finished = false
  let completed = 0
  const partial = new Promise((resolve) => { received = resolve })
  mockFetch(t, async (url) => {
    if (url.endsWith("/ocr")) return json(job())
    if (url.endsWith("/events")) return sse(new ReadableStream({ start(value) { controller = value } }))
    assert.equal(url, "/api/submissions/1")
    assert.equal(completed, 1, "the final submission fetch is separate from the OCR job")
    return json({ id: 1, latest_input: { content_text: "저장된 최종 본문" } })
  })
  const result = recognizeSubmission({ id: 1 }, new AbortController().signal, () => {}, region, (progress) => {
    if (progress.text === "읽는 중인 본문") received()
  }, () => { completed++ }).then((value) => { finished = true; return value })
  while (!controller) await new Promise((resolve) => setImmediate(resolve))
  controller.enqueue(encoder.encode(frame(1, "delta", { region_id: "problem", text: "읽는 중인 본문" })))
  await partial
  assert.equal(finished, false)
  assert.equal(completed, 0)
  controller.enqueue(encoder.encode(frame(2, "completed", {})))
  controller.close()
  assert.equal((await result).latest_input.content_text, "저장된 최종 본문")
})

test("reconnection preserves 64-bit IDs and does not append replayed deltas twice", async (t) => {
  let connections = 0
  const snapshots = []
  mockFetch(t, async (url, options) => {
    if (url.endsWith("/ocr")) return json(job())
    if (url.endsWith("/events")) {
      connections++
      if (connections === 1) return sse(stream([frame("9007199254740993", "delta", { text: "첫" })]))
      assert.equal(options.headers["Last-Event-ID"], "9007199254740993")
      assert.equal(options.credentials, "same-origin")
      return sse(stream([
        frame("9007199254740993", "delta", { text: "첫" }),
        frame("9007199254740994", "delta", { text: "번째" }),
        frame("9007199254740995", "completed", {}),
      ]))
    }
    if (url.includes("/ocr-jobs/")) return json(job())
    return json({ id: 1, latest_input: { content_text: "최종" } })
  })
  await recognizeSubmission({ id: 1 }, new AbortController().signal, () => {}, region, (value) => { snapshots.push(value) })
  assert.equal(connections, 2)
  assert.ok(snapshots.some((value) => value.text === "첫번째"))
  assert.ok(snapshots.every((value) => !value.text.includes("첫첫")))
})

test("repeated streaming failures fall back to status polling", async (t) => {
  let connections = 0
  mockFetch(t, async (url) => {
    if (url.endsWith("/ocr")) return json(job())
    if (url.endsWith("/events")) { connections++; throw new TypeError("connection interrupted") }
    if (url.includes("/ocr-jobs/")) return json(job(connections >= 3 ? "completed" : "running"))
    return json({ id: 1, latest_input: { content_text: "저장 결과" } })
  })
  const snapshots = []
  const result = await recognizeSubmission({ id: 1 }, new AbortController().signal, () => {}, region, (value) => { snapshots.push(value) })
  assert.equal(connections, 3)
  assert.equal(result.latest_input.content_text, "저장 결과")
  assert.ok(snapshots.some((value) => value.connection === "polling"))
})

test("authorization failures stop without polling or reconnecting", async (t) => {
  let requests = 0
  mockFetch(t, async (url) => {
    requests++
    if (url.endsWith("/ocr")) return json(job())
    return new Response("", { status: 401 })
  })
  await assert.rejects(recognizeSubmission({ id: 1 }, new AbortController().signal, () => {}, region), { status: 401 })
  assert.equal(requests, 2)
})

test("a failed OCR never turns partial text into a saved submission", async (t) => {
  mockFetch(t, async (url) => {
    if (url.endsWith("/ocr")) return json(job())
    assert.ok(url.endsWith("/events"))
    return sse(stream([frame(1, "delta", { text: "일부 내용" }), frame(2, "failed", { error_message: "OCR failed" })]))
  })
  await assert.rejects(recognizeSubmission({ id: 1 }, new AbortController().signal, () => {}, region), /OCR failed/)
})

test("abort and idle timeout close the stream connection", async (t) => {
  mockFetch(t, async (_url, options) => sse(new ReadableStream({
    start(controller) {
      options.signal.addEventListener("abort", () => controller.error(new DOMException("Aborted", "AbortError")), { once: true })
    },
  })))
  const parent = new AbortController()
  const running = connectOcrStream("job-1", "0", parent.signal, () => {}, () => {})
  parent.abort()
  await assert.rejects(running, { name: "AbortError" })
  await assert.rejects(connectOcrStream("job-1", "0", new AbortController().signal, () => {}, () => {}, 5), { name: "AbortError" })
})

function reviewText(text) {
  return createReviewProblem({ id: 104, latest_input: { content_text: text } })
}

test("enumerated OCR choices display as a list while formulas and saved source stay intact", () => {
  const text = String.raw`다음 식의 값을 고르시오.
\begin{enumerate}
\item \(\frac{1}{3}\pi r^{2}h\)
\item \(\sqrt{9}\)
\item \(x^2+1\)
\item 12
\item 없음
\end{enumerate}`
  const review = reviewText(text)
  const parts = review.draft[0].parts
  const displayed = parts.map(part => part.kind === "text" ? part.text : `[${part.latex}]`).join("")
  assert.match(displayed, /1\. \[\\frac/)
  assert.match(displayed, /2\. \[\\sqrt/)
  assert.match(displayed, /3\. \[x\^2\+1\]/)
  assert.match(displayed, /4\. 12\n5\. 없음/)
  assert.doesNotMatch(displayed, /\\(?:begin|end|item)/)
  assert.equal(parts.filter(part => part.kind === "math").length, 3)
  for (const part of parts.filter(part => part.kind === "math")) {
    assert.doesNotThrow(() => katex.renderToString(part.latex, { throwOnError: true, trust: false }))
  }
  assert.equal(serializeReviewContent(review.draft), text)
  assert.equal(serializeReviewContent(review.original), text)
})

test("bare formulas stop before the next list item instead of consuming its command", () => {
  const text = String.raw`\begin{enumerate}\item \frac{1}{2}\item \sqrt{9}\end{enumerate}`
  const review = reviewText(text)
  const parts = review.draft[0].parts
  assert.deepEqual(parts.filter(part => part.kind === "math").map(part => part.latex), [String.raw`\frac{1}{2}`, String.raw`\sqrt{9}`])
  assert.match(parts.filter(part => part.kind === "text").map(part => part.text).join(""), /1\. .*2\./s)
  assert.equal(serializeReviewContent(review.draft), text)
})

test("nested and separate lists keep their own numbering and preserve explicit labels", () => {
  const text = String.raw`\begin{enumerate}[label=\arabic*.]
\item 바깥 하나
\begin{itemize}\item 안쪽 항목\end{itemize}
\item[②] 바깥 둘
\item 바깥 셋
\end{enumerate}
\begin{enumerate}\item 새 목록\end{enumerate}`
  const review = reviewText(text)
  const displayed = review.draft[0].parts.map(part => part.text ?? "").join("")
  assert.match(displayed, /1\. 바깥 하나/)
  assert.match(displayed, /• 안쪽 항목/)
  assert.match(displayed, /② 바깥 둘/)
  assert.match(displayed, /3\. 바깥 셋/)
  assert.match(displayed, /1\. 새 목록/)
  assert.doesNotMatch(displayed, /\\arabic/)
  assert.equal(serializeReviewContent(review.draft), text)
})

test("editing a displayed choice or formula saves the edit rather than stale OCR source", () => {
  const text = String.raw`\begin{enumerate}\item 원래 글 \(x+1\)\item 두 번째 항목\end{enumerate}`
  const review = reviewText(text)
  const textPart = review.draft[0].parts.find(part => part.kind === "text" && part.text.includes("원래 글"))
  textPart.text = textPart.text.replace("원래 글", "고친 글")
  const formula = review.draft[0].parts.find(part => part.kind === "math")
  formula.latex = "x+2"
  const saved = serializeReviewContent(review.draft)
  assert.match(saved, /고친 글/)
  assert.match(saved, /\\\(x\+2\\\)/)
  assert.match(saved, /\n2\. 두 번째 항목/)
  assert.doesNotMatch(saved, /원래 글|x\+1|\\(?:begin|end|item)/)
  assert.equal(serializeReviewContent(review.original), text)
})

test("valid math environments remain formulas and real malformed math is not hidden", () => {
  const text = String.raw`\(\begin{aligned}x&=1\\y&=2\end{aligned}\) 그리고 \(\frac{1}{\)`
  const formulas = reviewText(text).draft[0].parts.filter(part => part.kind === "math")
  assert.equal(formulas.length, 2)
  assert.doesNotThrow(() => katex.renderToString(formulas[0].latex, { throwOnError: true }))
  assert.throws(() => katex.renderToString(formulas[1].latex, { throwOnError: true }))
  assert.equal(serializeReviewContent(reviewText(text).draft), text)
})

test("gateway 503 switches to queued/running status without retrying an unsupported stream", async (t) => {
  let connections = 0, polls = 0
  mockFetch(t, async (url) => {
    if (url.endsWith("/ocr")) return json(job("queued"))
    if (url.endsWith("/events")) {
      connections++
      return new Response("", { status: 503 })
    }
    if (url.includes("/ocr-jobs/")) return json(job(++polls === 1 ? "running" : "completed"))
    return json({ id: 1, latest_input: { content_text: "최종 결과" } })
  })
  const snapshots = []
  const result = await recognizeSubmission({ id: 1 }, new AbortController().signal, () => {}, region, value => snapshots.push(value))
  assert.equal(connections, 1)
  assert.equal(result.latest_input.content_text, "최종 결과")
  assert.deepEqual(snapshots.filter(s => s.connection === "polling").map(s => s.stage), ["queued", "running", "finalizing"])
})
