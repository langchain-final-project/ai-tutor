import { useEffect, useRef, useState } from "react"
import type { FormEvent, ReactNode } from "react"
import { MathFormula } from "./components/MathFormula"
import type { ContentPart, ProblemReview } from "./types/problemReview"
import {
  uploadPhoto,
  recognizeSubmission,
  createReviewProblem,
  loadReview,
  readReviewPhoto,
  saveReview,
  refreshTypeMatch,
  serializeReviewContent,
  ReviewApiError,
  isPhotoQuality,
} from "./api/problemOcr"
import type { OcrPhase, PhotoQuality, Submission } from "./api/problemOcr"
import { MathPad } from "./components/MathPad"
import { PhotoPicker } from "./components/PhotoPicker"
import { PhotoRegionSelector } from "./components/PhotoRegionSelector"
import type { PhotoRegion } from "./types/photoRegion"
import { isFullPhotoRegion, createPhotoRegionPreviewUrl } from "./utils/photoRegion"
import "./problem-review.css"
import { ProblemConditions } from "./components/ProblemConditions"
import { VisualConditionConfirmation } from "./components/VisualConditionConfirmation"
import { displayLatexSpacing } from "./utils/reviewLatex"
import { OperationProgress } from "./components/OperationProgress"
import { OcrLivePreview } from "./components/OcrLivePreview"
import type { OcrProgress } from "./utils/ocrProgress"
import { RecognitionTiming, useRecognitionTiming } from "./RecognitionTiming"
import { startTiming, useDisplayTiming, type ClientTiming } from "./utils/clientTiming"
import { TypeCandidateList, typeCandidateLabel } from "./components/TypeCandidateList"
import { VisualSourceComparison } from "./components/VisualSourceComparison"
import { bodyCandidateText, candidateText, comparisonSection, previewVisualSources, sameVisualSources } from "./utils/visualSourceChoices"
import type { VisualSection, VisualSource, VisualSources } from "./types/problemCondition"
import { tutorApi, tutorMessage } from "./api/tutorSession"
import { ApiError } from "./auth"
import type { TutorSnapshot, TutorTargetPreview, TutorTypeOption } from "./api/tutorSession"
import { openReviewedTutor } from "./review-tutor"
import { TutorText } from "./components/TutorText"
import { ReadableContent } from './components/ReadableContent'
import { OcrTableContent } from "./components/OcrTableContent"
import { reviewDisplayBlocks } from "./utils/reviewDisplay"

function PartContent({ part }: { part: ContentPart }) {
  if (part.kind === 'table') return <OcrTableContent value={part.text} />
  if (part.kind === "math") {
    return <MathFormula latex={part.latex} />
  }

  return <ReviewText text={part.text} />
}

function ReviewText({ text }: { text: string }) {
  const displayed = displayLatexSpacing(text)

  return (
    <>
      {displayed.split(/(\[UNREADABLE\]|\[판독불가\])/gi).map(
        (part, index) =>
          /^(\[UNREADABLE\]|\[판독불가\])$/i.test(part) ? (
            <mark
              key={index}
              className="review-unreadable"
              title="원본 사진과 비교해 수정해 주세요"
            >
              {part}
            </mark>
          ) : (
            <ReadableContent key={index} text={part} inline />
          ),
      )}
    </>
  )
}

function createEmptyProblem(imageUrl: string | null = null): ProblemReview {
  return { id: "", imageUrl, original: [], draft: [] }
}

const visualNotesSeparator = "\n\n[사진에서 확인한 조건]\n"

function restoreReviewDraft(submission: Submission, originalText: string, imageUrl: string | null) {
  const latest = submission.latest_input
  const separator = latest?.content_text.indexOf(visualNotesSeparator) ?? -1
  if (!latest || separator < 0) {
    return { problem: createReviewProblem(submission, originalText, imageUrl), visualNotes: "" }
  }
  const contentText = latest.content_text.slice(0, separator)
  return {
    problem: createReviewProblem({ ...submission, latest_input: { ...latest, content_text: contentText } }, originalText, imageUrl),
    visualNotes: latest.content_text.slice(separator + visualNotesSeparator.length),
  }
}

function rememberSubmission(id: number | null) {
  const url = new URL(window.location.href)
  if (id === null) url.searchParams.delete("submission")
  else url.searchParams.set("submission", String(id))
  window.history.replaceState(null, "", url)
}

export function ProblemReviewPage({ onConfirmed, onTutor, embedded = false, storageKey, restoreSaved = true, onBusyChange, initialSubmissionId, tutorType = null, tutorOptions }: {
  embedded?: boolean
  storageKey?: string
  restoreSaved?: boolean
  onBusyChange?: (busy: boolean) => void
  onConfirmed?: (submission: Submission) => void
  onTutor?: (session: TutorSnapshot) => void
  initialSubmissionId?: number | null
  tutorType?: TutorTypeOption | null
  tutorOptions?: ReactNode
}) {
const [problem, setProblem] = useState(() => createEmptyProblem())
const [selectedId, setSelectedId] = useState<string | null>(null)

const textDialogRef = useRef<HTMLDialogElement>(null)
const mathDialogRef = useRef<HTMLDialogElement>(null)

const [mathEdit, setMathEdit] = useState<{
  partId: string
  latex: string
} | null>(null)

const [textEdit, setTextEdit] = useState<{
  partId: string
  value: string
} | null>(null)

const [phase, setPhase] = useState<OcrPhase>("idle")
const [ocrProgress, setOcrProgress] = useState<OcrProgress | null>(null)
const timing = useRecognitionTiming()
const [ocrError, setOcrError] = useState("")
const ocrControllerRef = useRef<AbortController | null>(null)
const [submission, setSubmission] = useState<Submission | null>(null)
const uploadTiming = useRef<ClientTiming | null>(null)
const measureReview = useDisplayTiming(phase === "completed" ? submission?.id : undefined)
const [pendingPhoto, setPendingPhoto] = useState<{
  file: File
  submission: Submission | null
  imageUrl: string
} | null>(null)
const [photoQuality, setPhotoQuality] = useState<PhotoQuality | null>(null)
const [saving, setSaving] = useState<"save" | "confirm" | "classify" | null>(null)
const [photoRegion, setPhotoRegion] = useState<PhotoRegion | null>(null)
const [saveNotice, setSaveNotice] = useState("")
const [saveError, setSaveError] = useState("")
const [needsReload, setNeedsReload] = useState(false)
const [visualNotes, setVisualNotes] = useState("")
const [visualSources, setVisualSources] = useState<VisualSources>({})
const saveControllerRef = useRef<AbortController | null>(null)
const originalTextRef = useRef("")
const [targetPreview, setTargetPreview] = useState<{ key: string; value: TutorTargetPreview } | null>(null)
const [targetError, setTargetError] = useState("")
const [targetRetry, setTargetRetry] = useState(0)
const [targetChoiceId, setTargetChoiceId] = useState<string | null>(null)
const [startingTutor, setStartingTutor] = useState(false)
const tutorControllerRef = useRef<AbortController | null>(null)

const busy =
  phase === "restoring" || phase === "uploading" ||
  phase === "queued" || phase === "running"
const locked = busy || saving !== null || startingTutor
useEffect(() => { onBusyChange?.(locked) }, [locked, onBusyChange])
function remember(id: number | null) {
  if (!embedded) { rememberSubmission(id); return }
  if (!storageKey) return
  try { if (id === null) sessionStorage.removeItem(storageKey); else sessionStorage.setItem(storageKey,String(id)) } catch { /* Server records remain available. */ }
}
const liveReading = phase === "queued" || phase === "running"
const retakeRequired = phase === "quality_review" && photoQuality?.retake_required === true
const visibleReviewWarnings = (submission?.ocr_review?.review_warnings ?? []).filter(
  warning => !["orientation_uncertain", "orientation_unavailable"].includes(warning.code),
)
const showComparison = liveReading || phase === "restoring" || !!submission?.latest_input
const currentStep = submission?.latest_input ? 2 : liveReading || phase === "restoring" ? 1 : 0

const displayedPhotoRegion =
  submission?.selected_region ??
  (phase === "queued" || phase === "running"
    ? photoRegion
    : null)

let draftText = ""
let draftError = ""
try {
  draftText = serializeReviewContent(problem.draft)
  if (submission && !draftText.trim()) draftError = "문제 내용을 입력해 주세요."
  if (visualNotes.trim()) draftText += visualNotesSeparator + visualNotes.trim()
  if (draftText.length > 24000) draftError = "문제 내용은 24,000자 이하로 입력해 주세요."
} catch (error) {
  draftError = error instanceof Error ? error.message : "문제 내용을 확인해 주세요."
}

const savedVisualSources = submission?.visual_selection?.choices ?? {}
const hasEdits = !!submission &&
  (!!draftError || draftText !== submission.latest_input?.content_text ||
    !sameVisualSources(visualSources, savedVisualSources))
const confirmed = submission?.review_status === "confirmed" && !hasEdits
const targetPreviewKey = `${submission?.id}:${submission?.latest_input?.version_number}:${draftText}`
const targetOptions = targetPreview?.key === targetPreviewKey ? targetPreview.value : null
const targetSelectionRequired = targetOptions?.status === "selection_required"
const selectedTarget = targetSelectionRequired ? targetOptions.choices.find(choice => choice.id === targetChoiceId) ?? null : null
useEffect(() => {
  setTargetPreview(null)
  setTargetChoiceId(null)
  setTargetError("")
  if (!onTutor || !submission?.latest_input || phase !== "completed" || draftError) return
  const controller = new AbortController()
  const submissionId = submission.id
  const version = submission.latest_input.version_number
  const timeout = window.setTimeout(() => {
    void tutorApi.previewTargets(submissionId, version, draftText, controller.signal).then(value => {
      if (!controller.signal.aborted) setTargetPreview({ key: targetPreviewKey, value })
    }).catch(error => {
      if (!controller.signal.aborted) {
        if (error instanceof ApiError && error.status === 409) setNeedsReload(true)
        setTargetError(error instanceof ApiError ? tutorMessage(error) : error instanceof Error ? error.message : "풀 문제를 확인하지 못했어요. 다시 확인해 주세요.")
      }
    })
  }, 300)
  return () => { window.clearTimeout(timeout); controller.abort() }
}, [submission?.id, submission?.latest_input?.version_number, draftText, draftError, phase, !!onTutor, targetRetry])
const typeMatch = submission?.type_match
const currentTypeMatch = !hasEdits && typeMatch?.input_version_number === submission?.latest_input?.version_number
const visualPreview = previewVisualSources(submission, visualSources)
const hasBodyTable = problem.draft.some((block) => block.kind === "paragraph" && block.parts.some((part) => part.kind === "table"))
const clearedTable = savedVisualSources.table !== undefined && visualSources.table === undefined
const clearedFigure = savedVisualSources.visual !== undefined && visualSources.visual === undefined
const visibleExtraction = visualPreview.extraction && (clearedTable || clearedFigure)
  ? { ...visualPreview.extraction, conditions: visualPreview.extraction.conditions.filter(({ label }) =>
      !(clearedTable && label.startsWith("표")) && !(clearedFigure && label.startsWith("그림"))) }
  : visualPreview.extraction

function chooseVisualSource(section: VisualSection, source: VisualSource | null) {
  if (locked || needsReload || !submission || (source && candidateText(submission, section, source) === null)) return
  setVisualSources((current) => {
    const next = { ...current }
    if (source) next[section] = source
    else delete next[section]
    return next
  })
  setSaveError("")
  const label = section === "table" ? "표" : "그림"
  setSaveNotice(source ? `${source === "qwen" ? "Qwen" : "OmniEdu"}의 ${label} 설명을 선택했어요. 저장하면 풀이에도 반영됩니다.`
    : `${label} 설명 선택을 해제했어요. 원본에서 직접 확인한 조건을 적고 변경 사항을 저장해 주세요.`)
}

function chooseBodySource(source: VisualSource) {
  const latest = submission?.latest_input
  const candidate = bodyCandidateText(submission, source)
  if (!submission || !latest || locked || needsReload || candidate === null) return
  const bodyEdited = serializeReviewContent(problem.draft) !== latest.content_text.split(visualNotesSeparator)[0]
  if (bodyEdited && !window.confirm("현재 수정 중인 본문을 선택한 모델의 본문으로 교체할까요?")) return
  setProblem(createReviewProblem({
    ...submission, latest_input: { ...latest, content_text: candidate },
  }, originalTextRef.current, problem.imageUrl))
  setSelectedId(null)
  setSaveError("")
  setSaveNotice("선택한 본문을 원본과 비교한 뒤 저장·확인 완료해 주세요.")
}

async function refreshClassification() {
  const latest = submission?.latest_input
  if (!submission || !latest?.confirmed_at || hasEdits || locked || saveControllerRef.current || needsReload) return
  const controller = new AbortController()
  saveControllerRef.current = controller
  const timeout = window.setTimeout(() => controller.abort(), 30_000)
  setSaving("classify")
  setSaveError("")
  setSaveNotice("")
  try {
    const result = await refreshTypeMatch(submission.id, latest.version_number, controller.signal)
    if (saveControllerRef.current !== controller) return
    setSubmission((current) => current?.id === submission.id && current.latest_input?.version_number === latest.version_number
      ? { ...current, type_match: result } : current)
    setSaveNotice("저장된 문제 내용으로 유형 후보를 다시 확인했습니다.")
  } catch (error) {
    if (saveControllerRef.current !== controller) return
    if (error instanceof ReviewApiError && error.status === 409) setNeedsReload(true)
    setSaveError(controller.signal.aborted ? "유형 확인 시간이 초과됐습니다. 다시 시도해 주세요."
      : error instanceof Error ? error.message : "유형 후보를 확인하지 못했습니다.")
  } finally {
    window.clearTimeout(timeout)
    if (saveControllerRef.current === controller) { saveControllerRef.current = null; setSaving(null) }
  }
}

useEffect(() => {
  const imageUrl = problem.imageUrl
  return () => { if (imageUrl) URL.revokeObjectURL(imageUrl) }
}, [problem.imageUrl])

useEffect(() => {
  const viewport = window.visualViewport
  if (!viewport) return

  // 모바일 기본 키보드가 올라와도 편집창과 적용 버튼을 볼 수 있게 합니다.
  const syncViewport = () => {
    const inset = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop)
    for (const dialog of [textDialogRef.current, mathDialogRef.current]) {
      dialog?.style.setProperty("--review-visible-height", `${viewport.height}px`)
      dialog?.style.setProperty("--review-keyboard-inset", `${inset}px`)
    }
  }

  syncViewport()
  viewport.addEventListener("resize", syncViewport)
  viewport.addEventListener("scroll", syncViewport)
  return () => {
    viewport.removeEventListener("resize", syncViewport)
    viewport.removeEventListener("scroll", syncViewport)
  }
}, [])

useEffect(() => {
  let savedId: string | null = initialSubmissionId ? String(initialSubmissionId) : null
  try { if (savedId === null) savedId = embedded ? storageKey && restoreSaved ? sessionStorage.getItem(storageKey) : null : new URL(window.location.href).searchParams.get("submission") } catch { /* Continue without local restoration. */ }
  if (savedId !== null) {
    const id = Number(savedId)
    if (/^[1-9]\d*$/.test(savedId) && Number.isSafeInteger(id)) {
      void restoreSubmission(id)
    } else {
      setPhase("failed")
      setOcrError("문제 주소를 확인해 주세요.")
    }
  }

  return () => {
    const controller = ocrControllerRef.current
    ocrControllerRef.current = null
    controller?.abort()
    const saveController = saveControllerRef.current
    saveControllerRef.current = null
    saveController?.abort()
    const tutorController = tutorControllerRef.current
    tutorControllerRef.current = null
    tutorController?.abort()
  }
}, [initialSubmissionId])

async function restoreSubmission(id: number) {
  ocrControllerRef.current?.abort()
  timing.mark("restored")
  const controller = new AbortController()
  ocrControllerRef.current = controller
  const timeout = window.setTimeout(() => controller.abort(), 30_000)
  setPhase("restoring")
  setOcrProgress(null)
  setOcrError("")

  try {
    const result = await loadReview(id, controller.signal)
    if (ocrControllerRef.current !== controller) return
    const imageUrl = URL.createObjectURL(result.photo)
    originalTextRef.current = result.originalText
    const restored = restoreReviewDraft(result.submission, result.originalText, imageUrl)
    setProblem(restored.problem)
    setVisualNotes(restored.visualNotes)
    setVisualSources(result.submission.visual_selection?.choices ?? {})
    setSubmission(result.submission)
    setPhotoRegion(result.submission.selected_region ?? null)
    setSelectedId(null)
    setNeedsReload(false)
    setSaveError("")
    setSaveNotice("")
    setPhase("completed")
    remember(result.submission.id)
  } catch (error) {
    if (ocrControllerRef.current !== controller) return
    setPhase("failed")
    setOcrError(controller.signal.aborted
      ? "불러오기 시간이 초과됐습니다. 다시 시도해 주세요."
      : error instanceof Error ? error.message : "저장된 문제를 불러오지 못했습니다.")
  } finally {
    window.clearTimeout(timeout)
    controller.abort()
    if (ocrControllerRef.current === controller) ocrControllerRef.current = null
  }
}

function startPhotoRecognition(file: File, imageUrl: string, selectedAt: number) {
  ocrControllerRef.current?.abort()
  ocrControllerRef.current = null
  timing.mark("photo-selected", selectedAt)
  uploadTiming.current = null
  setPhase("region_review")
  setOcrProgress(null)
  setPendingPhoto({ file, submission: null, imageUrl })
  setPhotoQuality(null)
  setPhotoRegion(null)
  setOcrError("")
  setSelectedId(null)
  setProblem(createEmptyProblem(imageUrl))
  setVisualNotes("")
  setVisualSources({})
  setSubmission(null)
  setSaveNotice("")
  setSaveError("")
  setNeedsReload(false)
  originalTextRef.current = ""
  remember(null)
  textDialogRef.current?.close()
  mathDialogRef.current?.close()
}

async function recognizeUploadedPhoto(
  uploaded: Submission,
  imageUrl: string,
  controller: AbortController,
  region: PhotoRegion,
) {
  const timeout = window.setTimeout(() => controller.abort(), 600_000)
  const trace = uploadTiming.current ?? startTiming("ocr")
  trace.resume()
  setPhase("queued")
  setOcrProgress(null)
  setOcrError("")

  try {
    if (!isFullPhotoRegion(region)) {
      const previewUrl = await createPhotoRegionPreviewUrl(
        imageUrl,
        region,
        controller.signal,
      )

      if (ocrControllerRef.current !== controller) {
        URL.revokeObjectURL(previewUrl)
        return
      }

      setProblem((current) => ({
        ...current,
        imageUrl: previewUrl,
      }))
    }
    timing.mark("ocr-started")
    trace.step("prepare")
    const result = await recognizeSubmission(uploaded, controller.signal, (nextPhase) => {
      if (ocrControllerRef.current === controller) setPhase(nextPhase)
    }, region, (progress) => {
      if (ocrControllerRef.current === controller) setOcrProgress(progress)
    }, () => trace.step("ocr"))
    if (ocrControllerRef.current !== controller) return

    timing.mark("ocr-finished")
    let displayedUrl = imageUrl
    if (result.image_rotation_ccw || (result.selected_region && !isFullPhotoRegion(result.selected_region))) {
      const photo = await readReviewPhoto(result.id, controller.signal)
      if (ocrControllerRef.current !== controller) return
      displayedUrl = URL.createObjectURL(photo)
    }
    if (ocrControllerRef.current !== controller) return
    originalTextRef.current = result.latest_input!.content_text
    trace.step("fetch")
    measureReview(result.id, trace)
    setProblem(createReviewProblem(result, originalTextRef.current, displayedUrl))
    setSubmission(result)
    setVisualSources(result.visual_selection?.choices ?? {})
    setPhotoRegion(result.selected_region ?? null)
    remember(result.id)
    timing.mark("completed")
    setPhase("completed")
  } catch (error) {
    if (ocrControllerRef.current !== controller) return
    timing.mark(controller.signal.aborted ? "cancelled" : "failed")
    setPhase("failed")
    setOcrError(
      controller.signal.aborted
        ? "인식 대기 시간을 초과했습니다. 서버 작업은 계속될 수 있습니다."
        : error instanceof Error
          ? error.message
          : "문제 인식에 실패했습니다.",
    )
  } finally {
    window.clearTimeout(timeout)
    if (ocrControllerRef.current === controller) {
      ocrControllerRef.current = null
    }
    controller.abort()
  }
}

async function continuePhotoRecognition() {
  if (!pendingPhoto || !photoRegion ||
    (phase !== "region_review" && phase !== "quality_review") ||
    photoQuality?.retake_required || locked || ocrControllerRef.current) return

  const pending = pendingPhoto
  const region = photoRegion
  const controller = new AbortController()
  ocrControllerRef.current = controller
  const timeout = window.setTimeout(() => controller.abort(), 30_000)
  setPhase("uploading")
  setOcrError("")

  try {
    let uploaded = pending.submission

    // 범위를 확정한 뒤 업로드하고, 품질 경고 확인 후에는 업로드를 재사용합니다.
    if (!uploaded) {
      timing.mark("upload-started")
      const trace = startTiming("ocr")
      uploaded = await uploadPhoto(pending.file, controller.signal)
      if (ocrControllerRef.current !== controller) return
      trace.step("upload")
      uploadTiming.current = trace
      timing.mark("upload-finished")

      const quality = uploaded.photo_quality
      if (!isPhotoQuality(quality)) {
        throw new Error("사진 품질 검사 결과를 확인하지 못했습니다. API 서버를 확인해 주세요.")
      }

      setPhotoQuality(quality)
      if (quality.retake_required) {
        timing.mark("failed")
        setPendingPhoto(null)
        setPhase("quality_review")
        return
      }

      setPendingPhoto({ ...pending, submission: uploaded })
      if (quality.status === "warning") {
        setPhase("quality_review")
        return
      }
    }

    window.clearTimeout(timeout)
    setPendingPhoto(null)
    await recognizeUploadedPhoto(uploaded, pending.imageUrl, controller, region)
  } catch (error) {
    if (ocrControllerRef.current !== controller) return
    timing.mark(controller.signal.aborted ? "cancelled" : "failed")
    if (error instanceof ReviewApiError && error.photoQuality?.retake_required) {
      setPhotoQuality(error.photoQuality)
      setPendingPhoto(null)
      setPhase("quality_review")
      return
    }
    setPhase("failed")
    setOcrError(controller.signal.aborted
      ? "사진 업로드 시간이 초과됐습니다. 다시 시도해 주세요."
      : error instanceof Error ? error.message : "사진 업로드에 실패했습니다.")
  } finally {
    window.clearTimeout(timeout)
    if (ocrControllerRef.current === controller) ocrControllerRef.current = null
    controller.abort()
  }
}

function choosePhoto(file: File): boolean {
  if (locked || ocrControllerRef.current || saveControllerRef.current) return false

  if (
    hasEdits &&
    !window.confirm("사진을 바꾸면 저장하지 않은 수정 내용이 사라집니다. 계속할까요?")
  ) {
    return false
  }

  startPhotoRecognition(file, URL.createObjectURL(file), performance.now())
  return true
}

async function persistReview(confirm: boolean) {
  const latest = submission?.latest_input
  if (!submission || !latest || locked || saveControllerRef.current || needsReload) return
  if (confirm && confirmed) return submission
  if (!confirm && !hasEdits) return submission
  if (draftError) { setSaveError(draftError); return }

  const controller = new AbortController()
  saveControllerRef.current = controller
  const timeout = window.setTimeout(() => controller.abort(), 30_000)
  setSaving(confirm ? "confirm" : "save")
  setSaveNotice("")
  setSaveError("")

  try {
    const updated = await saveReview(
      submission.id, draftText, latest.version_number, confirm, controller.signal,
      visualSources,
    )
    if (saveControllerRef.current !== controller) return
    if (!updated.latest_input || (confirm && updated.review_status !== "confirmed")) {
      throw new Error("저장 상태를 확인하지 못했습니다. 최신 내용을 다시 불러와 주세요.")
    }

    setSubmission(updated)
    const restored = restoreReviewDraft(updated, originalTextRef.current, problem.imageUrl)
    setProblem(restored.problem)
    setVisualNotes(restored.visualNotes)
    setVisualSources(updated.visual_selection?.choices ?? {})
    setSelectedId(null)
    setSaveNotice(confirm ? "문제 내용 확인을 완료하고 저장했습니다." : "수정본을 저장했습니다.")
    return updated
  } catch (error) {
    if (saveControllerRef.current !== controller) return
    if (error instanceof ReviewApiError && error.status === 409) {
      setNeedsReload(true)
      setSaveError("다른 곳에서 내용이 변경되었습니다. 작성 중인 내용은 유지됩니다. 최신 내용을 불러온 뒤 다시 확인해 주세요.")
    } else {
      setSaveError(controller.signal.aborted
        ? "저장 응답을 확인하지 못했습니다. 작성 중인 내용은 유지됩니다. 최신 내용을 불러와 저장 상태를 확인해 주세요."
        : error instanceof Error ? error.message : "저장하지 못했습니다. 다시 시도해 주세요.")
    }
  } finally {
    window.clearTimeout(timeout)
    if (saveControllerRef.current === controller) {
      saveControllerRef.current = null
      setSaving(null)
    }
  }
}

async function startReviewedProblem() {
  if (!onTutor || locked || tutorControllerRef.current || !targetOptions || (targetSelectionRequired && !selectedTarget) || needsReload || draftError) return
  const selected = selectedTarget
  const controller = new AbortController()
  tutorControllerRef.current = controller
  setStartingTutor(true)
  setSaveError("")
  const timeout = window.setTimeout(() => controller.abort(), 60_000)
  try {
    const saved = await persistReview(true)
    if (!saved || tutorControllerRef.current !== controller || controller.signal.aborted) return
    const session = await openReviewedTutor(saved, selected, controller.signal, tutorApi, tutorType)
    if (!controller.signal.aborted && tutorControllerRef.current === controller) onTutor(session)
  } catch (error) {
    if (tutorControllerRef.current === controller) setSaveError(controller.signal.aborted
      ? "튜터 시작 응답을 확인하지 못했어요. 저장한 내용으로 다시 시도해 주세요."
      : error instanceof ApiError ? tutorMessage(error) : error instanceof Error ? error.message : "튜터를 시작하지 못했어요. 다시 시도해 주세요.")
  } finally {
    window.clearTimeout(timeout)
    if (tutorControllerRef.current === controller) { tutorControllerRef.current = null; setStartingTutor(false) }
  }
}

function reloadLatest() {
  if (!submission || locked) return
  if (hasEdits && !window.confirm("저장하지 않은 수정 내용을 버리고 최신 내용을 불러올까요?")) return
  void restoreSubmission(submission.id)
}

const phaseMessage: Record<OcrPhase, string> = {
  idle: "사진을 선택하면 인식한 내용이 여기에 표시됩니다.",
  restoring: "저장된 문제와 원본 사진을 불러오고 있어요.",
  uploading: "사진을 업로드하고 흔들림·가림·잘림을 확인하고 있어요.",
  quality_review: retakeRequired
    ? "문제를 읽기 어려운 사진이에요. 다시 촬영하거나 다른 사진을 올려주세요."
    : "사진 상태를 직접 확인한 뒤 인식을 계속할지 선택해 주세요.",
  region_review: "인식할 문제의 범위를 확인해 주세요.",
  queued: "문제 인식 순서를 기다리고 있어요.",
  running: "문제 사진을 읽고 결과를 확인하고 있어요. 필요하면 한 번 더 인식합니다.",
  completed: "인식이 완료됐어요. 원본과 비교해 주세요.",
  failed: "문제 인식을 완료하지 못했어요.",
}

function selectPart(part: ContentPart) {
  if (locked) return
  setSelectedId(part.id)

  if (part.kind !== "math") {
    setTextEdit({
      partId: part.id,
      value: displayLatexSpacing(part.text),
    })

    textDialogRef.current?.showModal()
  } else {
    setMathEdit({
      partId: part.id,
      latex: part.latex,
    })

    mathDialogRef.current?.showModal()
  }
}

function applyTextEdit(event: FormEvent<HTMLFormElement>) {
  event.preventDefault()
  if (!textEdit) return

  const { partId, value } = textEdit

  setProblem((current) => ({
    ...current,
    draft: current.draft.map((block) => {
      if (block.kind !== "paragraph") return block

      return {
        ...block,
        parts: block.parts.map((part) => {
          if (part.id === partId && part.kind !== "math") {
            return { ...part, text: value }
          }

          return part
        }),
      }
    }),
  }))

  textDialogRef.current?.close()
  setSaveNotice("")
}

function applyMathEdit(latex: string) {
  if (!mathEdit) return

  const partId = mathEdit.partId

  setProblem((current) => ({
    ...current,
    draft: current.draft.map((block) => {
      if (block.kind !== "paragraph") return block

      return {
        ...block,
        parts: block.parts.map((part) => {
          if (part.id === partId && part.kind === "math") {
            return { ...part, latex }
          }

          return part
        }),
      }
    }),
  }))

  mathDialogRef.current?.close()
  setSaveNotice("")
}


  const selectedPart = problem.draft
    .flatMap((block) => (
      block.kind === "paragraph" ? block.parts : []
    ))
    .find((part) => part.id === selectedId)

  const Content = embedded ? "div" : "main"
  return (
    <div className={`review-page ${embedded ? "question-photo-review" : ""} ${showComparison ? "review-page--compare" : "review-page--prepare"}`}>
      {!embedded && <header className="review-header">
        <a className="review-brand" href="/home">딛고</a>
        <span className="review-badge">
          {phase === "region_review" ? "범위 확인"
            : phase === "quality_review" ? (retakeRequired ? "재촬영 필요" : "사진 확인")
            : phase === "restoring" ? "불러오는 중"
            : phase === "uploading" ? "사진 확인 중" : busy ? "인식 중"
            : confirmed ? "확인 완료" : hasEdits ? "수정 중"
              : phase === "completed" ? "확인 대기" : "문제 등록"}
        </span>
      </header>}

      <Content className="review-main">
        <div className="review-heading">
          <h1>문제 내용 확인</h1>
          <p>원본과 비교하고, 다른 부분을 눌러 수정해 주세요.</p>
        </div>

        {!embedded && <ol className="review-steps" aria-label="문제 등록 진행 단계">
          {[
            ["사진·범위", "문제 하나를 선택해요"],
            ["문제 인식", "사진 속 내용을 읽어요"],
            ["내용 확인", "비교하고 수정해요"],
          ].map(([label, description], index) => (
            <li
              key={label}
              className={index < currentStep ? "is-complete" : ""}
              aria-current={currentStep === index ? "step" : undefined}
            >
              <span className="review-step-number" aria-hidden="true">{index < currentStep ? "✓" : index + 1}</span>
              <div>
                <span className="review-step-label">{label}</span>
                <span className="review-step-description">{description}</span>
              </div>
            </li>
          ))}
        </ol>}

        {!embedded && <RecognitionTiming timing={timing} />}

        <div className="review-workspace">
        <section
          className="review-section review-photo-panel"
          data-scanning={phase === "running" && ocrProgress?.stage !== "finalizing"}
          aria-labelledby="review-photo-title"
        >
          <h2 id="review-photo-title">
            {displayedPhotoRegion && !isFullPhotoRegion(displayedPhotoRegion)
              ? "선택한 문제 사진"
              : embedded ? "문제 사진" : "원본 사진"}
          </h2>

          <PhotoPicker
            onSelect={choosePhoto}
            imageUrl={problem.imageUrl}
            disabled={locked}
            retakeRequired={retakeRequired}
            layout={null}
            
            photoContent={phase === "region_review" && pendingPhoto ? (
              <PhotoRegionSelector
                key={pendingPhoto.imageUrl}
                imageUrl={pendingPhoto.imageUrl}
                onChange={setPhotoRegion}
              />
            ) : undefined}
            photoNotice={phase === "quality_review" && photoQuality ? (
              <div className="review-quality-warning" role="region" aria-labelledby="review-quality-title">
                <h3 id="review-quality-title">
                  {retakeRequired ? "문제 사진을 다시 촬영해 주세요" : "사진을 한 번 확인해 주세요"}
                </h3>
                <ul>
                  {photoQuality.warnings.map((warning) => (
                    <li key={warning.code}>{warning.message}</li>
                  ))}
                </ul>
                <p>
                  {retakeRequired
                    ? "새 사진을 올린 뒤 품질 검사를 통과하면 문제 인식을 진행할 수 있어요."
                    : "문제 전체가 선명하게 보이는지 확인해 주세요. 사진을 바꾸거나 이 사진으로 계속할 수 있어요."}
                </p>
                {!retakeRequired && pendingPhoto && (
                  <button type="button" disabled={locked} onClick={() => void continuePhotoRecognition()}>
                    사진 확인했어요 · 인식 계속하기
                  </button>
                )}
              </div>
            ) : undefined}
          />
          {phase === "region_review" && pendingPhoto && (
            <div className="review-region-actions">
              <p className="review-help">
                {isFullPhotoRegion(photoRegion)
                  ? "전체 사진이 선택되어 있어요. 사진 전체를 인식할 수 있어요."
                  : "선택한 범위만 인식해요. 본문·선택지·필요한 그림과 표가 모두 포함됐는지 확인해 주세요."}
              </p>
              <button
                type="button"
                disabled={locked || !photoRegion}
                onClick={continuePhotoRecognition}
              >
                이 범위 인식하기
              </button>
            </div>
          )}
          {submission?.image_orientation?.status === "corrected" && (
            <p className="review-help">사진 방향을 자동으로 보정했어요.</p>
          )}
          {!showComparison && (
            <div className="review-photo-status">
              {phase === "uploading" ? <OperationProgress label="문제 사진을 올리고 있어요" detail="업로드와 사진 상태 확인이 끝나면 인식을 시작해요." /> :
                <p className="review-help" role="status">{phaseMessage[phase]}</p>}
              {ocrError && <p className="review-error" role="alert">{ocrError}</p>}
            </div>
          )}
        </section>

        {showComparison && (
        <div className="review-result-panel">
        <section
          className="review-section"
          aria-labelledby="review-content-title"
        >
          <div className="review-section-heading">
            <h2 id="review-content-title">인식한 내용</h2>
          </div>

          {!liveReading && <p className="review-help" role="status">
            {embedded && phase === "completed" ? "문제 내용이 맞는지 확인하고, 잘못 읽은 부분을 고쳐 주세요."
              : confirmed && phase === "completed" ? "문제 내용 확인이 완료됐어요."
              : phase === "completed" && hasEdits ? "수정한 내용을 저장하거나 확인을 완료해 주세요."
                : phaseMessage[phase]}
          </p>}
          {ocrError && <p className="review-error" role="alert">{ocrError}</p>}

          {phase === "completed" && submission !== null && visibleReviewWarnings.length > 0 && (
            <div hidden className="review-quality-warning" role="region" aria-labelledby="review-ocr-title">
              <h3 id="review-ocr-title">원본과 비교해서 확인할 부분이 있어요</h3>
              <ul>
                {visibleReviewWarnings.map((warning, index) => (
                  <li key={`${warning.code}-${index}`}>
                    {warning.message}
                    {comparisonSection(warning) !== null ? (
                      <VisualSourceComparison warning={warning} section={comparisonSection(warning)!}
                        submission={submission} choices={visualSources} disabled={locked || needsReload}
                        onChoose={chooseVisualSource} />
                    ) : warning.first_text && warning.second_text && (
                      <details>
                        <summary>두 인식 결과 비교</summary>
                        <p>{warning.first_label ?? "첫 번째 인식"}</p>
                        <pre className="review-candidate-text">{warning.first_text}</pre>
                        <p>{warning.second_label ?? "두 번째 인식"}</p>
                        <pre className="review-candidate-text">{warning.second_text}</pre>
                        {warning.code === "hybrid_body_difference" && (
                          <div className="review-actions">
                            <button type="button" disabled={locked || needsReload || bodyCandidateText(submission, "qwen") === null}
                              onClick={() => chooseBodySource("qwen")}>Qwen 본문 사용</button>
                            <button type="button" disabled={locked || needsReload || bodyCandidateText(submission, "omniedu") === null}
                              onClick={() => chooseBodySource("omniedu")}>OmniEdu 본문 사용</button>
                          </div>
                        )}
                      </details>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="review-content" aria-busy={busy && !liveReading}>
            {liveReading ? <OcrLivePreview progress={ocrProgress} /> : (
              <>
            {problem.draft.length === 0 && (
              <p className="review-help">
                {busy ? "인식 결과를 기다리고 있어요." : "인식한 내용이 아직 없습니다."}
              </p>
            )}
            {reviewDisplayBlocks(problem.draft).map((block) => {
              if (block.kind !== "paragraph") return null

              return (
                <div key={block.id} className="review-paragraph">
                  {block.parts.map((part) => part.kind === 'table' ? (
                    <div key={part.id} className="review-table-part"><OcrTableContent value={part.text}/>
                    </div>
                  ) : part.kind === "text" ? (
                    <span
                      key={part.id}
                      role="button"
                      tabIndex={locked ? -1 : 0}
                      aria-disabled={locked}
                      aria-pressed={selectedId === part.id}
                      className="review-part review-text-part"
                      onClick={() => selectPart(part)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault()
                          selectPart(part)
                        }
                      }}
                    >
                      <ReviewText text={part.text} />
                    </span>
                  ) : (
                    <button
                      key={part.id}
                      type="button"
                      disabled={locked}
                      className="review-part"
                      aria-pressed={selectedId === part.id}
                      onClick={() => selectPart(part)}
                    >
                      <PartContent part={part} />
                    </button>
                  ))}
                </div>
              )
            })}
              </>
            )}
          </div>
        </section>

        {phase === "completed" && onTutor && targetSelectionRequired && (
          <section className="review-section" aria-labelledby="review-target-title">
            <h2 id="review-target-title">이번에 풀 문제 선택</h2>
            <p className="review-help">공통 표·그림·조건은 함께 사용해요. 풀 문제만 골라 주세요.</p>
            <div className="tutor-target-options" role="group" aria-label="이번에 풀 소문항 선택">
              {targetOptions.choices.map(choice => <button key={choice.id} type="button" className="solution-button is-secondary"
                disabled={locked} aria-pressed={targetChoiceId === choice.id} onClick={() => setTargetChoiceId(choice.id)}>
                <strong>{choice.label}</strong><TutorText text={choice.display_text} />
              </button>)}
            </div>
            {!targetOptions.choices.length && <p className="review-error">{targetOptions.message}</p>}
          </section>
        )}
        {phase === "completed" && (
          <>
          {(!!visibleExtraction?.conditions.length || !!visualPreview.tableText?.trim() && !/^(?:해당\s*)?없음\.?$/.test(visualPreview.tableText.trim())) && <ProblemConditions
            extraction={visibleExtraction}
            tableText={clearedTable ? undefined : visualPreview.tableText}
            hideTables={hasBodyTable}
          />}
          <VisualConditionConfirmation submission={submission} choices={visualSources}
            disabled={locked || needsReload} onConfirm={chooseVisualSource} />
          </>
        )}
        {phase === "completed" && typeMatch && (
          <section hidden className="review-section" aria-labelledby="review-type-title">
            <div className="review-section-heading">
              <h2 id="review-type-title">유형 후보 · 확인 필요</h2>
              <button type="button" disabled={locked || hasEdits || needsReload || !submission?.latest_input?.confirmed_at}
                onClick={() => void refreshClassification()}>
                {saving === "classify" ? "유형 확인 중…" : "유형 다시 확인"}
              </button>
            </div>
            {!currentTypeMatch ? (
              <p className="review-help">수정한 내용을 저장한 뒤 해당 내용의 유형 결과를 확인해 주세요.</p>
            ) : (
              <>
                <p className="review-help">
                  {typeMatch.selected_type && typeMatch.scope && `${typeMatch.scope.grade ? `중${typeMatch.scope.grade} · ` : ""}${typeMatch.scope.unit_name}. `}
                  {typeMatch.crosscheck?.observation ? "본문과 자료를 보고 문제의 개념을 확인했어요."
                    : typeMatch.coverage?.status === "no_compatible_reference" ? "문제은행에서 이 조건에 맞는 유형의 참고 문항을 찾지 못했어요."
                    : typeMatch.status === "unsupported" ? "현재 유형 분류 범위를 벗어난 문제예요."
                    : typeMatch.status === "needs_review" ? "유형을 정하기 전에 문제 내용을 확인해 주세요."
                      : "학습 참고용 후보예요. 유형이나 풀이의 정확성이 확정된 결과는 아니에요."}
                </p>
                {typeMatch.selected_type && (
                  <p className="review-help">학습 참고 유형: {typeCandidateLabel(typeMatch.selected_type)}</p>
                )}
                {!typeMatch.selected_type && <p className="review-help">{typeMatch.crosscheck?.observation
                  ? `문제에서 확인한 개념: ${typeMatch.crosscheck.observation.concept_name}. 현재 대응하는 문제은행 유형을 연결하지 못해 추천 연결을 보류했어요.`
                  : '유형 자동 선택을 보류했어요. 유형 다시 확인으로 재시도하거나, 유형 선택 없이 풀이를 시작할 수 있어요.'}</p>}
                {!!typeMatch.candidates?.length && (
                  <TypeCandidateList candidates={typeMatch.candidates} />
                )}
                {typeMatch.reasons?.slice(0, 2).map((reason, index) => (
                  <p className="review-help" key={index}>{reason}</p>
                ))}
              </>
            )}
          </section>
        )}
        {selectedPart && <section
          className="review-section review-selection"
          aria-labelledby="review-selection-title"
        >
          <h2 id="review-selection-title">선택한 부분</h2>

          <div aria-live="polite" aria-atomic="true">
            <p className="review-selection-kind">
              {selectedPart.kind === "math" ? "수식" : "본문"}
            </p>
            <div className="review-selected-content">
              <PartContent part={selectedPart} />
            </div>
          </div>
        </section>}

        {submission?.latest_input && tutorOptions && <details className="review-section">
          <summary>단원과 유형 직접 선택 (선택)</summary>{tutorOptions}
        </details>}
        {submission?.latest_input && (
          <section className={`review-completion${onTutor ? " is-tutor-entry" : ""}`} aria-label={onTutor ? "문제 확인과 풀이 시작" : "수정본 저장과 확인 완료"} aria-busy={saving !== null || startingTutor}>
            {!onTutor && <p className="review-help">
              {hasEdits ? "아직 저장하지 않은 수정 내용이 있어요."
                : confirmed ? "확인 완료한 내용이 저장되어 있어요."
                  : "문제 내용이 맞는지 확인하고, 잘못 읽은 부분을 고쳐 주세요."}
            </p>}
            {draftError && <p className="review-error" role="alert">{draftError}</p>}
            {saveError && <p className="review-error" role="alert">{saveError}</p>}
            {startingTutor && <OperationProgress label="풀이를 준비하고 있어요" />}
            {saveNotice && <p className="review-help" role="status">{saveNotice}</p>}
            {onTutor && !targetOptions && !targetError && <p className="review-help" role="status">풀 문제를 확인하고 있어요…</p>}
            {targetError && <p className="review-error" role="alert">{targetError} <button type="button" disabled={locked || needsReload} onClick={() => setTargetRetry(value => value + 1)}>다시 확인하기</button></p>}
            {needsReload && (
              <button type="button" className="review-reload" disabled={locked} onClick={reloadLatest}>
                최신 내용 불러오기
              </button>
            )}
            {!onTutor && <button type="button" className="review-save"
              disabled={locked || !hasEdits || !!draftError || needsReload}
              onClick={() => void persistReview(false)}>
              {saving === "save" ? "저장 중…" : "수정본 저장"}
            </button>}
            {!onTutor && <button type="button" className="review-confirm"
              disabled={locked || confirmed || !!draftError || needsReload}
              onClick={() => void persistReview(true)}>
              {saving === "confirm" ? "확인 완료 처리 중…" : confirmed ? "확인 완료됨" : "문제 내용 확인 완료"}
            </button>}
            {onTutor && <button type="button" className="review-confirm review-start q-button is-navy" disabled={locked || !!draftError || needsReload || !targetOptions || targetSelectionRequired && !selectedTarget}
              onClick={() => void startReviewedProblem()}>
              {startingTutor ? "풀이 준비 중…" : "풀이 시작"}
            </button>}
            {confirmed && onConfirmed && <button type="button" className="review-confirm" disabled={locked}
              onClick={() => submission && onConfirmed(submission)}>
              풀이에 사용할 식 입력
            </button>}
          </section>
        )}
        </div>
        )}
        </div>
      </Content>
      <dialog
        ref={textDialogRef}
        className="review-editor"
        aria-labelledby="review-editor-title"
        onClose={() => setTextEdit(null)}
      >
        <form onSubmit={applyTextEdit}>
          <h2 id="review-editor-title">본문 수정</h2>

          <label htmlFor="review-text-input">
            수정할 내용
          </label>

          <textarea
            id="review-text-input"
            value={textEdit?.value ?? ""}
            onChange={(event) => {
              const value = event.currentTarget.value

              setTextEdit((current) => (
                current ? { ...current, value } : null
              ))
            }}
            rows={4}
            maxLength={24000}
            required
            autoFocus
          />

          <div className="review-editor-actions">
            <button
              type="button"
              onClick={() => textDialogRef.current?.close()}
            >
              취소
            </button>

            <button type="submit" className="review-apply">
              수정 적용
            </button>
          </div>
        </form>
      </dialog>
      <dialog
        ref={mathDialogRef}
        className="review-editor review-math-editor"
        aria-labelledby="review-math-title"
        onClose={() => setMathEdit(null)}
      >
        {mathEdit && (
          <MathPad
            key={mathEdit.partId}
            initialLatex={mathEdit.latex}
            onApply={applyMathEdit}
            onCancel={() => mathDialogRef.current?.close()}
          />
        )}
      </dialog>
    </div>
  )
}
