import { OperationProgress } from "./OperationProgress"
import { createReviewProblem } from "../api/problemOcr"
import { ReadableContent } from './ReadableContent'
import { completeMathPrefix, ocrProgressMessage, studentOcrPreviewText } from "../utils/ocrProgress"
import type { OcrProgress } from "../utils/ocrProgress"
import { MathFormula } from "./MathFormula"
import { OcrTableContent } from "./OcrTableContent"
import { completeTablePreview } from "../utils/ocrTables"
import { reviewDisplayBlocks } from "../utils/reviewDisplay"

export function OcrLivePreview({ progress }: { progress: OcrProgress | null }) {
  const polling = progress?.connection === "polling"
  const visibleText = studentOcrPreviewText(progress?.text ?? "")
  const text = completeTablePreview(completeMathPrefix(visibleText))
  const preview = createReviewProblem({
    id: 0,
    review_status: "awaiting_input",
    latest_input: { content_text: text, version_number: 1, confirmed_at: null },
  })

  return (
    <div className="review-live-preview" aria-label="문제 인식 진행 상황">
      <OperationProgress
        label={progress ? ocrProgressMessage(progress) : "문제 인식을 준비하고 있어요."}
        detail={polling ? "인식이 끝나면 결과가 여기에 표시돼요." : "사진 속 글자와 수식을 확인하는 데 시간이 걸릴 수 있어요."}
        skeleton={!text.trim()}
      />
      {progress && progress.attempt > 1 && (
        <p className="review-help">다시 읽은 내용을 확인하고 있어요.</p>
      )}
      {text.trim() && (
        <div className="review-live-text" aria-live="off">
          {reviewDisplayBlocks(preview.draft).map((block) => block.kind === "paragraph" && (
            <div key={block.id}>
              {block.parts.map((part) => part.kind === 'table' ? <OcrTableContent key={part.id} value={part.text}/> : part.kind === "math" ? (
                <MathFormula key={part.id} latex={part.latex} pending />
              ) : (
                <ReadableContent key={part.id} text={part.text} inline />
              ))}
            </div>
          ))}
        </div>
      )}
      {!!visibleText && text.length < visibleText.length && (
        <span className="review-help">수식을 읽고 있어요…</span>
      )}
    </div>
  )
}
