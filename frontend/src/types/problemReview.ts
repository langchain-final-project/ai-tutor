// 문장 안의 본문과 수식 구분
export type ContentPart =
  | { id: string; kind: "table"; text: string }
  | {
      id: string
      kind: "text"
      text: string
      // 목록 번호는 표시용으로만 적용하고 수정하지 않은 원문 보존
      source?: { text: string; raw: string }
    }
  | {
      id: string
      kind: "math"
      latex: string
      // 수정하지 않은 수식은 OCR 구분 기호와 공백까지 보존
      source?: { latex: string; raw: string }
    }

// 도형에서 읽은 조건
export type FigureCondition = {
  id: string
  kind: "label" | "length" | "angle" | "parallel" | "perpendicular"
  target: string
  value: string
  reviewStatus: "needs_review" | "confirmed"
}

export type ReviewBlock =
  | {
      id: string
      kind: "paragraph"
      parts: ContentPart[]
    }
  | {
      id: string
      kind: "figure"

      // 원본 사진에서 도형의 위치가 확인되지 않은 경우 null 사용
      region: {
        x: number
        y: number
        width: number
        height: number
      } | null

      conditions: FigureCondition[]
    }

export type ProblemReview = {
  id: string
  imageUrl: string | null

  // 편집과 분리해 보존하는 최초 인식 결과
  original: ReviewBlock[]

  // 사용자가 수정 중인 초안
  draft: ReviewBlock[]
}
