export type OcrProgress = {
  stage: string
  attempt: number
  text: string
  connection: "live" | "reconnecting" | "polling"
}

export function initialOcrProgress(): OcrProgress {
  return { stage: "queued", attempt: 1, text: "", connection: "live" }
}

export function updateOcrProgress(
  previous: OcrProgress,
  event: string,
  data: Record<string, unknown>,
): OcrProgress {
  let next = previous
  if (Number.isInteger(data.attempt) && Number(data.attempt) > previous.attempt) {
    next = { ...previous, attempt: Number(data.attempt), text: "" }
  }
  if (event === "queued" || event === "running") {
    return { ...next, stage: event }
  }
  if (event === "stage" && typeof data.stage === "string") {
    return { ...next, stage: data.stage }
  }
  if (event === "attempt_complete") return { ...next, stage: "checking" }
  if (event === "completed") return { ...next, stage: "finalizing" }

  // 재시도나 보조 영역의 결과를 한 문장에 이어 붙이지 않습니다.
  // 전체 문제의 임시 본문만 표시하고 결합 결과는 완료 후 조회합니다.
  const wholeProblem = data.region_id === undefined || data.region_id === "problem"
  if (!wholeProblem) return next
  if (event === "region_start") return { ...next, text: "" }
  if (event === "delta" && typeof data.text === "string") {
    return { ...next, text: (next.text + data.text).slice(0, 24_000) }
  }
  if (event === "region_complete" && typeof data.text === "string") {
    return { ...next, text: data.text.slice(0, 24_000) }
  }
  return next
}

const stageLabels: Record<string, string> = {
  visual_routing: "보기·선택지의 글과 그림을 구분하고 있어요.",
  terra: "잘라낸 도형·그래프·표에서 조건을 읽어 문제 자료에 저장하고 있어요.",
  // queued: "문제를 읽을 순서를 기다리고 있어요.",
  running: "문제 인식을 시작하고 있어요.",
  orientation: "사진 방향을 확인하고 있어요.",
  layout: "글·수식·그림의 위치를 확인하고 있어요.",
  qwen: "문제 내용을 읽고 있어요.",
  omniedu: "그림·그래프·표를 추가로 읽고 있어요.",
  omniedu_fallback: "Qwen이 끝까지 읽지 못해 OmniEdu로 전체 문제를 다시 읽고 있어요.",
  paddle: "문제 내용을 읽고 있어요.",
  formula: "수식을 확인하고 있어요.",
  assembly: "본문과 수식을 정리하고 있어요.",
  retry: "읽기 어려운 부분을 다시 읽고 있어요.",
  checking: "인식한 내용을 확인하고 있어요.",
  verification: "원본 사진과 인식 내용을 비교하고 있어요.",
  conditions: "그림에 적힌 조건을 확인하고 있어요.",
  finalizing: "완료된 인식 결과를 불러오고 있어요.",
}

export function ocrProgressMessage(progress: OcrProgress): string {
  if (progress.stage === "finalizing") return stageLabels.finalizing
  if (progress.connection === "reconnecting") return "진행 상황을 다시 연결하고 있어요."
  if (progress.connection === "polling") return progress.stage === "queued" ? stageLabels.queued : "문제와 수식을 읽고 있어요."
  return stageLabels[progress.stage] ?? "문제 인식을 진행하고 있어요."
}

// Filter only the student preview. Raw streaming text and unreadable diagnostics stay intact.
export function studentOcrPreviewText(raw: string): string {
  const headings = ["[본문과선택지]", "[표]", "[그림에표시된정보]", "[그림에서읽은조건]", "[판독불가]"]
  const normalized = raw.replace(/\r\n?/g, "\n")
  const lastLine = normalized.lastIndexOf("\n") + 1
  const tail = normalized.slice(lastLine).trim().replace(/\s/g, "")
  // A heading can arrive across multiple deltas. Wait until its closing bracket arrives.
  const text = tail.startsWith("[") && !tail.includes("]") && headings.some(heading => heading.startsWith(tail))
    ? normalized.slice(0, lastLine) : normalized
  const marker = /(?:^|\n)[\t ]*\[(본문\s*과\s*선택지|표|그림(?:에\s*표시된\s*정보|에서\s*읽은\s*조건)|판독\s*불가)\][\t ]*/g
  const matches = [...text.matchAll(marker)]
  if (!matches.length) return text.trim()
  const visible = [text.slice(0, matches[0].index).trim()]
  for (let index = 0; index < matches.length; index++) {
    const match = matches[index]
    const heading = match[1].replace(/\s/g, "")
    const value = text.slice(match.index! + match[0].length, matches[index + 1]?.index ?? text.length).trim()
    if (heading === "본문과선택지") visible.push(value)
    if (heading === "표") {
      const plain = value.replace(/[*_`]/g, "").trim()
      const placeholder = plain.replace(/[\s.!。]/g, "").toLowerCase()
      const pendingEmpty = ["없음", "없습니다", "없다", "해당없음", "해당사항없음", "표가없습니다", "표는없음", "n/a", "none"].some(value => value.startsWith(placeholder))
      const empty = !plain || pendingEmpty || /^[\s\-–—]+$/.test(plain) || /^(?:(?:해당\s*사항|해당|표가|표는)\s*)?(?:없음|없습니다|없다|N\/A|none)[.!。]?$/i.test(plain)
      if (!empty) visible.push(`[표]\n${value}`)
    }
  }
  return visible.filter(Boolean).join("\n\n")
}

// 아직 닫히지 않은 수식 구분 기호는 다음 토큰을 기다립니다.
export function completeMathPrefix(text: string): string {
  let closing = ""
  let start = -1
  let braceDepth = 0
  let braceStart = -1
  for (let i = 0; i < text.length; i++) {
    if (closing) {
      if (text.startsWith(closing, i)) {
        i += closing.length - 1
        closing = ""
        start = -1
      } else if (text[i] === "\\") {
        i++
      }
      continue
    }
    if (text[i] === "\\") {
      if (i === text.length - 1) return text.slice(0, i)
      if (text[i + 1] === "(" || text[i + 1] === "[") {
        start = i
        closing = text[i + 1] === "(" ? "\\)" : "\\]"
      }
      i++
    } else if (text[i] === "{") {
      if (braceDepth++ === 0) braceStart = i
    } else if (text[i] === "}") {
      braceDepth = Math.max(0, braceDepth - 1)
    } else if (text[i] === "$") {
      start = i
      closing = text[i + 1] === "$" ? "$$" : "$"
      i += closing.length - 1
    }
  }
  if (closing) return text.slice(0, start)
  if (braceDepth > 0) {
    const markers = [...text.slice(0, braceStart).matchAll(/\\[A-Za-z]+|[A-Za-z0-9]+\s*[_^]/g)]
    const last = markers.at(-1)
    return text.slice(0, last?.index ?? braceStart)
  }
  return text
}
