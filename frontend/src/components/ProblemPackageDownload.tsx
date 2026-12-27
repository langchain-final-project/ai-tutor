import { useEffect, useRef, useState } from "react"
import { downloadProblemPackage } from "../api/problemOcr"
import type { Submission } from "../api/problemOcr"

export function ProblemPackageDownload({ submission, disabled, hasEdits }: {
  submission: Submission | null
  disabled: boolean
  hasEdits: boolean
}) {
  const controllerRef = useRef<AbortController | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    setLoading(false)
    setError("")
    return () => {
      controllerRef.current?.abort()
      controllerRef.current = null
    }
  }, [submission?.id])

  async function download() {
    if (!submission?.problem_package || disabled || hasEdits || controllerRef.current) return
    const controller = new AbortController()
    controllerRef.current = controller
    setLoading(true)
    setError("")
    try {
      const { blob, filename } = await downloadProblemPackage(submission.id, controller.signal)
      if (controller.signal.aborted) return
      const url = URL.createObjectURL(blob)
      const link = document.createElement("a")
      link.href = url
      link.download = filename
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (error) {
      if (!controller.signal.aborted) setError(error instanceof Error ? error.message : "문제 자료를 내려받지 못했어요.")
    } finally {
      if (controllerRef.current === controller) {
        controllerRef.current = null
        setLoading(false)
      }
    }
  }

  if (!submission?.problem_package) return null
  return (
    <section className="review-section review-package" aria-label="문제 자료 저장">
      <h2>문제 자료</h2>
      <p className="review-help">
        {submission.problem_package.status === "source_only"
          ? "전체 문제 사진과 인식한 내용을 함께 보관했어요. 그림·표는 원본에서 확인해 주세요."
          : `본문·수식과 그림에서 읽은 후보 조건을 담은 JSON, 원본에서 자른 그림·표 ${submission.problem_package.visuals.length}개를 함께 내려받아요.`}
      </p>
      <button type="button" onClick={() => void download()} disabled={disabled || hasEdits || loading}>
        {loading ? "문제 자료 준비 중…" : "문제 자료 다운로드"}
      </button>
      {hasEdits && <p className="review-help">수정한 내용을 먼저 저장해 주세요.</p>}
      {error && <p className="review-error" role="alert">{error}</p>}
    </section>
  )
}
