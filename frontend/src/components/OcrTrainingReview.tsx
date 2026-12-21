import { send } from "../auth"
import { useEffect, useState } from "react"

type CollectionState = {
  status: "approved" | "revoked" | "not_approved"
  reasons: string[]
  progress: {
    collected_problem_count: number
    threshold: number
    remaining: number
    ready_for_training_review: boolean
  }
}

export function OcrTrainingReview({ submissionId, version, confirmed, blocked }: {
  submissionId: number; version: number; confirmed: boolean; blocked: boolean
}) {
  const [state, setState] = useState<CollectionState | null>(null)
  const [error, setError] = useState("")
  useEffect(() => {
    const controller = new AbortController()
    setState(null)
    setError("")
    void send(`/submissions/${submissionId}/training-review`, {
      credentials: "same-origin", signal: controller.signal,
    }).then(async (response) => {
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail
        : "수집 현황을 불러오지 못했어요. API를 재시작한 뒤 다시 확인해 주세요.")
      if (!controller.signal.aborted) setState(data as CollectionState)
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "수집 현황을 불러오지 못했어요.")
    })
    return () => controller.abort()
  }, [submissionId, version, confirmed])

  return <section className="review-section" aria-labelledby="training-collection-title">
    <h2 id="training-collection-title">OCR 수정자료 수집 현황</h2>
    <p className="review-help">수정한 뒤 ‘문제 내용 확인 완료’를 누르면 본문·수식·선택지가 자동으로 수집돼요.</p>
    {error && <p className="review-error" role="alert">{error}</p>}
    {state && <>
      <p className="review-help" aria-live="polite">
        수집된 문제: {state.progress.collected_problem_count} / {state.progress.threshold}
      </p>
      {blocked ? <p className="review-help">현재 수정 중인 내용은 저장하고 확인 완료하면 반영돼요.</p>
        : state.status === "approved" ? <p className="review-help">이 수정본이 자동 수집됐어요. 별도로 승인할 필요 없어요.</p>
          : state.status === "revoked" ? <p className="review-help">이 수정본은 수집에서 제외된 상태예요.</p>
            : state.reasons.map((reason) => <p className="review-help" key={reason}>{reason}</p>)}
      <p className="review-help">{state.progress.ready_for_training_review
        ? "추가 학습을 검토할 수량이 모였어요. 아직 학습은 자동 실행되지 않아요."
        : `추가 학습 검토 기준까지 ${state.progress.remaining}개 남았어요.`}</p>
    </>}
  </section>
}
