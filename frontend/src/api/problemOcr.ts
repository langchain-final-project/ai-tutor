import type {ContentPart, ProblemReview, ReviewBlock, } from "../types/problemReview"
import type { PhotoRegion } from "../types/photoRegion"
import type { LayoutDetection } from "../types/problemLayout"
import type { ConditionExtraction, VisualSection, VisualSources } from "../types/problemCondition"
import { createLatexListFormatter, splitLooseLatex } from "../utils/reviewLatex"
import { tableSourceParts } from "../utils/ocrTables"
import { connectOcrStream, OcrStreamHttpError } from "./ocrStream"
import { initialOcrProgress, updateOcrProgress } from "../utils/ocrProgress"
import type { OcrProgress } from "../utils/ocrProgress"

export type OcrPhase =
  | "idle"
  | "restoring"
  | "uploading"
  | "quality_review"
  | "region_review"
  | "queued"
  | "running"
  | "completed"
  | "failed"

export type PhotoQuality = {
  policy_version: string
  status: "warning" | "no_warning"
  retake_required: boolean
  warnings: {
    code: string
    message: string
  }[]
}

export function isPhotoQuality(value: unknown): value is PhotoQuality {
  if (!value || typeof value !== "object") return false
  const quality = value as Partial<PhotoQuality>
  return typeof quality.policy_version === "string" &&
    (quality.status === "warning" || quality.status === "no_warning") &&
    typeof quality.retake_required === "boolean" &&
    Array.isArray(quality.warnings) &&
    quality.warnings.every((warning) =>
      warning && typeof warning.code === "string" && typeof warning.message === "string"
    )
}

export type Submission = {
  id: number
  hybrid_transcription?: {
    merged_sections?: Record<string, string>
    visual_sources?: Record<string, string>
    qwen?: { model?: string; status?: string; transcription?: { sections?: Record<string, string> | null; format_valid?: boolean } | null }
    omniedu?: { model?: string; status?: string; transcription?: { sections?: Record<string, string> | null; format_valid?: boolean } | null }
    terra?: { model?: string; status?: string; transcription?: { sections?: Record<string, string> | null; format_valid?: boolean } | null }
  } | null
  visual_selection?: {
    choices: VisualSources
    source_ocr_result_id: number
    sections: Record<string, string>
  } | null
  trained_transcription?: { prompt_version?: string; sections?: Record<string, string> | null } | null
  training_collection_available?: boolean
  problem_package?: {
    schema_version: "web-problem-package-v1"
    status: "ready" | "source_only"
    input_version_number: number
    coordinate_space?: { name: "ocr_image"; image_size: [number, number] }
    visuals: { id: string; kind: "figure" | "graph" | "table"; asset_id: string; bbox?: [number, number, number, number] }[]
    visual_facts?: unknown[]
    visual_conditions?: { id: string; image_id: string; image_ref: string; kind: string; target: string;
      value: string | null; unit: string | null; status: "candidate" | "uncertain"; evidence: string;
      evidence_region: { image_id: string; coordinate_space: "normalized_crop_0_1"; bbox: number[] } | null;
      content_accuracy_verified: false }[]
    visual_condition_extraction?: { schema_version: "visual-condition-extraction-v1"; status: string;
      condition_count: number; review_status: string; content_accuracy_verified: false }
    visual_readings?: { asset_id: string; status: string; message?: string }[]
    visual_review_status?: "needs_review" | "not_applicable"
    validation?: {
      status: string
      content_accuracy_verified: false
      solver_ready: false
      issues: { code: string; message: string; asset_id?: string }[]
    }
  } | null
  photo_quality?: PhotoQuality
  type_match?: UnitTypeMatch | null
  ocr_review?: {
    attempt_count: number
    selected_attempt: number
    selection_reason: string
    review_warnings: {
      code: string
      message: string
      first_text?: string
      second_text?: string
      first_label?: string
      second_label?: string
      section?: VisualSection
    }[]
  } | null
  region_assembly?: {
    schema_version: "region-assembly-v1"
    status: "assembled" | "fallback"
    coordinate_space: "ocr_image"
    image_size: [number, number]
    blocks: {
      region_id: string
      kind: string
      bbox: [number, number, number, number]
      parent_id: string | null
      reading_order: number
      order: number
      text: string
    }[]
  } | null
  selected_region?: PhotoRegion | null
  layout_detection?: LayoutDetection | null
  condition_extraction?: ConditionExtraction | null
  image_rotation_ccw?: number
  image_orientation?: {
    status: "corrected" | "unchanged" | "uncertain" | "unavailable" | "skipped"
    rotation_ccw: number
    score?: number | null
  } | null
  review_status: "awaiting_input" | "needs_review" | "confirmed"
  latest_input: {
    content_text: string
    version_number: number
    confirmed_at: string | null
  } | null

}

export type UnitTypeMatch = {
  coverage?: { status: string; missing_reference_concepts?: string[] }
  selection_policy_version?: string
  purpose?: "tutoring_reference"
  is_provisional?: boolean
  input_context?: {
    confirmed: boolean
    selected_visual_sources: Record<string, string>
    classification_text_sha256: string
  }
  error_code?: string
  status: "classified" | "candidates" | "needs_review" | "unsupported"
  method: "exact_match" | "retrieval" | "hybrid" | "manual" | "terra_visual_crosscheck" | "confirmed_problem_rule"
  crosscheck?: { status: string; observation?: { concept_name: string; task: string } }
  scope: { grade: number | null; semester: number | null; unit_code: string; unit_name: string }
  bank_question_count: number
  bank_type_count: number
  input_version_number: number
  selected_type: { source_topic_code: string; source_topic_name: string } | null
  matched_question_id: string | null
  reasons: string[]
  candidates: {
    source_topic_code: string
    source_topic_name: string
    scope?: { grade: number | null; semester: number | null; unit_code: string; unit_name: string }
    score: number
    score_name: string
    semantic_reasons?: string[]
    semantic_compatible?: boolean
    reasons: string[]
    reference_questions: { id: string; question_text: string }[]
  }[]
}

export class ReviewApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public photoQuality: PhotoQuality | null = null,
  ) {
    super(message)
    this.name = "ReviewApiError"
  }
}

type OcrJob = {
  id: string
  status: "queued" | "running" | "completed" | "failed"
  error_message: string | null
  selected_region?: PhotoRegion | null
}

async function request<T>(
  path: string,
  options: RequestInit,
): Promise<T> {
  const response = await fetch(`/api${path}`, { ...options, credentials: "same-origin" })
  const payload = await response.json().catch(() => null)

  if (!response.ok) {
    if (response.status === 401) window.location.replace("/login")
    const detail = payload?.detail
    throw new ReviewApiError(
      response.status,
      typeof detail === "string" ? detail
        : typeof detail?.message === "string" ? detail.message
          : `요청에 실패했습니다. (${response.status})`,
      response.status === 422 && detail?.code === "photo_retake_required" &&
        isPhotoQuality(detail.photo_quality) && detail.photo_quality.retake_required
        ? detail.photo_quality : null,
    )
  }

  if (payload === null) {
    throw new Error("사진 API의 응답 형식을 확인해 주세요.")
  }

  return payload as T
}

export type VisualHelpMode = "hint" | "explain"

export function requestVisualHelp(
  submissionId: number,
  version: number | null,
  choiceId: string | null,
  mode: VisualHelpMode,
  signal: AbortSignal,
) {
  return request<{ message: string; mode: VisualHelpMode; source: "visual_reference" }>(
    "/submissions/" + submissionId + "/visual-help",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, expected_input_version_number: version, target_choice_id: choiceId }),
      signal,
    },
  )
}

export function saveReview(
  submissionId: number,
  contentText: string,
  expectedVersionNumber: number,
  confirm: boolean,
  signal: AbortSignal,
  visualSources?: VisualSources,
): Promise<Submission> {
  return request<Submission>(
    `/submissions/${submissionId}/${confirm ? "confirm" : "input"}`,
    {
      method: confirm ? "POST" : "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        content_text: contentText,
        expected_version_number: expectedVersionNumber,
        ...(visualSources !== undefined ? { visual_sources: visualSources } : {}),
      }),
      signal,
    },
  )
}

export async function downloadProblemPackage(submissionId: number, signal: AbortSignal): Promise<{ blob: Blob; filename: string }> {
  const response = await fetch(`/api/submissions/${submissionId}/package`, { signal, credentials: "same-origin" })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new ReviewApiError(response.status,
      typeof payload?.detail === "string" ? payload.detail : "문제 자료를 내려받지 못했어요.")
  }
  const filename = response.headers.get("Content-Disposition")?.match(/filename="(problem-\d+-v\d+\.zip)"/)?.[1]
    ?? `problem-${submissionId}.zip`
  return { blob: await response.blob(), filename }
}

export async function loadReview(submissionId: number, signal: AbortSignal) {
  const path = `/submissions/${submissionId}`
  const [submission, history, photo] = await Promise.all([
    request<Submission>(path, { signal }),
    request<{ origin: string; content_text: string }[]>(
      `${path}/input/history`,
      { signal },
    ),
    readReviewPhoto(submissionId, signal),
  ])

  if (!submission.latest_input) {
    throw new Error("아직 문제 인식이 완료되지 않았습니다.")
  }

  const original = history.find((version) => version.origin === "ocr")
  if (!original) throw new Error("OCR 원문을 불러오지 못했습니다.")

  return {
    submission,
    originalText: original.content_text,
    photo,
  }
}

export function refreshTypeMatch(submissionId: number, expectedVersionNumber: number, signal: AbortSignal): Promise<UnitTypeMatch> {
  return request<UnitTypeMatch>(`/submissions/${submissionId}/type-match`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ expected_version_number: expectedVersionNumber }),
    signal,
  });
}

export async function readReviewPhoto(submissionId: number, signal: AbortSignal): Promise<Blob> {
  const response = await fetch(`/api/submissions/${submissionId}/photo?corrected=true&selected=true`, { signal, credentials: "same-origin" })
  if (!response.ok) {
    if (response.status === 401) window.location.replace("/login")
    throw new ReviewApiError(response.status, "문제 사진을 불러오지 못했습니다.")
  }
  return response.blob()
}

function waitForPoll(signal: AbortSignal): Promise<void> {
  signal.throwIfAborted()

  return new Promise((resolve, reject) => {
    const abort = () => {
      window.clearTimeout(timer)
      reject(signal.reason)
    }

    const timer = window.setTimeout(() => {
      signal.removeEventListener("abort", abort)
      resolve()
    }, 1000)

    signal.addEventListener("abort", abort, { once: true })
  })
}

export async function uploadPhoto(
  file: File,
  signal: AbortSignal,
): Promise<Submission> {
  const form = new FormData()
  form.append("files", file)

  return request<Submission>("/submissions/photo", {
    method: "POST",
    body: form,
    signal,
  })
}

export async function recognizeSubmission(
  submission: Submission,
  signal: AbortSignal,
  onStatus: (phase: OcrPhase) => void,
  region: PhotoRegion,
  onProgress: (progress: OcrProgress) => void = () => {},
  onJobCompleted?: () => void,
): Promise<Submission> {
  onStatus("queued")
  let progress = initialOcrProgress()
  onProgress(progress)

  let job = await request<OcrJob>(`/submissions/${submission.id}/ocr`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ region }),
    signal,
  })

  const accepted = job.selected_region
  if (!accepted || accepted.coordinate_space !== region.coordinate_space ||
    accepted.image_size.some((value, index) => value !== region.image_size[index]) ||
    accepted.bbox.some((value, index) => value !== region.bbox[index])) {
    throw new Error("선택한 문제 범위를 서버에서 확인하지 못했습니다. API 서버를 다시 시작해 주세요.")
  }

  let afterId = "0"
  const maxStreamAttempts = 3
  let streamFailures = 0
  let pollFailures = 0

  function terminalConnectionError(error: unknown) {
    return (error instanceof ReviewApiError || error instanceof OcrStreamHttpError) &&
      [400, 401, 403, 404].includes(error.status)
  }

  while (true) {
    signal.throwIfAborted()

    if (job.status === "failed") {
      throw new Error(job.error_message || "문제 인식에 실패했습니다.")
    }

    if (job.status === "completed") {
      if (progress.stage !== "finalizing") {
        progress = { ...progress, stage: "finalizing" }
        onProgress(progress)
      }
      onJobCompleted?.()
      const result = await request<Submission>(
        `/submissions/${submission.id}`,
        { signal },
      )

      if (!result.latest_input?.content_text.trim()) {
        throw new Error("완료된 인식 내용을 가져오지 못했습니다.")
      }

      return result
    }

    if (job.status !== "queued" && job.status !== "running") {
      throw new Error("OCR 작업 상태를 확인해 주세요.")
    }

    onStatus(job.status)
    if (progress.connection === "polling" && progress.stage !== job.status) {
      progress = { ...progress, stage: job.status }
      onProgress(progress)
    }

    if (streamFailures < maxStreamAttempts) {
      let unsupported = false
      try {
        await connectOcrStream(job.id, afterId, signal, (event) => {
          if (event.event === "stream_error") throw new Error("진행 이벤트를 다시 연결해야 합니다.")
          if (!event.id || !/^\d+$/.test(event.id)) {
            throw new Error("진행 이벤트 번호가 올바르지 않습니다.")
          }
          if (BigInt(event.id) <= BigInt(afterId)) return
          const payload: unknown = JSON.parse(event.data)
          if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
            throw new Error("진행 이벤트 형식이 올바르지 않습니다.")
          }
          const data = payload as Record<string, unknown>
          afterId = event.id
          progress = updateOcrProgress(progress, event.event, data)
          onProgress(progress)

          if (event.event === "queued" || event.event === "running") {
            job = { ...job, status: event.event }
            onStatus(event.event)
          }
          if (event.event === "completed" || event.event === "failed") {
            job = {
              ...job,
              status: event.event,
              error_message: typeof data.error_message === "string" ? data.error_message : null,
            }
            return false
          }
        }, () => {
          progress = { ...progress, connection: "live" }
          onProgress(progress)
        })
        if (["completed", "failed"].includes(job.status)) continue
      } catch (error) {
        signal.throwIfAborted()
        if (terminalConnectionError(error)) throw error
        // A gateway can explicitly disable the event stream. The OCR job is still running.
        unsupported = error instanceof OcrStreamHttpError && error.status === 503
      }
      streamFailures = unsupported ? maxStreamAttempts : streamFailures + 1
      const polling = streamFailures >= maxStreamAttempts
      progress = {
        ...progress,
        connection: polling ? "polling" : "reconnecting",
        stage: polling ? job.status : progress.stage,
      }
      onProgress(progress)
    }

    // 완료 이벤트를 받지 못한 경우에도 서버에 저장된 상태를 조회합니다.
    await waitForPoll(signal)
    try {
      job = await request<OcrJob>(`/ocr-jobs/${job.id}`, { signal })
      pollFailures = 0
    } catch (error) {
      signal.throwIfAborted()
      if (terminalConnectionError(error) || ++pollFailures >= 3) throw error
    }
  }
}

// 구분 기호가 있는 수식만 분리하고, 나머지 본문과 줄바꿈은 보존합니다.
function parseReviewContent(text: string): ReviewBlock[] {
  const chunks = tableSourceParts(text)
  if (chunks.some(chunk => chunk.kind === 'table')) {
    const parts: ContentPart[] = []
    for (const chunk of chunks) {
      if (chunk.kind === 'table') parts.push({id:`part-${parts.length}`,kind:'table',text:chunk.text})
      else for (const block of parseReviewContent(chunk.text)) if (block.kind === 'paragraph')
        for (const part of block.parts) parts.push({...part,id:`part-${parts.length}`})
    }
    return [{id:'paragraph-1',kind:'paragraph',parts}]
  }
  const parts: ContentPart[] = []
  const formatListText = createLatexListFormatter()
  const mathPattern =
    /\\\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\]|(?<!\\)\$\$([\s\S]*?)(?<!\\)\$\$|(?<!\\)\$([^$\n]+)(?<!\\)\$/g
  let cursor = 0

  function addText(value: string) {
    for (const piece of splitLooseLatex(value)) {
      const id = `part-${parts.length}`

      if (piece.kind === "text") {
        const displayed = formatListText(piece.text)
        parts.push({
          id,
          kind: "text",
          text: displayed,
          ...(displayed !== piece.text ? { source: { text: displayed, raw: piece.text } } : {}),
        })
      } else {
        parts.push({
          id,
          kind: "math",
          latex: piece.latex,
          source: {
            latex: piece.latex,
            raw: piece.raw,
          },
        })
      }
    }
  }

  for (const match of text.matchAll(mathPattern)) {
    const index = match.index!
    addText(text.slice(cursor, index))

    const latex = match[1] ?? match[2] ?? match[3] ?? match[4]
    if (latex.trim()) {
      parts.push({
        id: `part-${parts.length}`,
        kind: "math",
        latex: latex.trim(),
        source: { latex: latex.trim(), raw: match[0] },
      })
    } else {
      addText(match[0])
    }

    cursor = index + match[0].length
  }

  addText(text.slice(cursor))

  return [
    { id: "paragraph-1", kind: "paragraph", parts },
  ]
}

export function serializeReviewContent(blocks: ReviewBlock[]): string {
  return blocks.map((block) => {
    if (block.kind !== "paragraph") {
      throw new Error("도형 조건을 포함한 문제의 저장은 아직 연결되지 않았습니다.")
    }

    // Keep matched LaTeX list boundaries together. Editing a formatted list
    // part saves readable labels throughout this block.
    const editedList = block.parts.some(part => part.kind === "text" && part.source && part.source.text !== part.text)
    return block.parts.map((part) => {
      if (part.kind === 'table') return part.text
      if (part.kind === "text") return !editedList && part.source?.text === part.text ? part.source.raw : part.text
      if (part.source?.latex === part.latex) return part.source.raw
      return `\\(${part.latex}\\)`
    }).join("")
  }).join("\n\n")
}

export function createReviewProblem(
  submission: Submission,
  originalText = submission.latest_input?.content_text ?? "",
  imageUrl: string | null = null,
): ProblemReview {
  const text = submission.latest_input?.content_text ?? ""

  return {
    id: String(submission.id),
    imageUrl,
    original: parseReviewContent(originalText),
    draft: parseReviewContent(text),
  }
}
