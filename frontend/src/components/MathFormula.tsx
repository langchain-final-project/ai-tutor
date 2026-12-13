import { mathMarkup } from '../content-display'
import "katex/dist/katex.min.css"
import '../readable-content.css'

export function MathFormula({ latex, pending = false, displayMode = false }: { latex: string; pending?: boolean; displayMode?: boolean }) {
  const markup = mathMarkup(latex,displayMode)
  if (pending && !markup.valid) return <span className="review-stream-math-pending" title="수식을 읽고 있어요">…</span>

  return (
    <span
      className="review-formula"
      dangerouslySetInnerHTML={{ __html: markup.html }}
    />
  )
}
