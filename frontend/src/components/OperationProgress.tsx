import { useEffect, useState } from "react"
import { waitNotice } from "../utils/operationProgress"
import "../operation-progress.css"

type ProgressProps = {
  label: string
  detail?: string
  teacher?: string
  skeleton?: boolean
  startedAt?: number
}

// Keep the one-second updates inside this small component, away from the editor.
export function OperationProgress({ label, detail, teacher, skeleton, startedAt }: ProgressProps) {
  const [mounted] = useState(Date.now)
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  const elapsed = Math.max(0, Math.floor((now - (startedAt ?? mounted)) / 1000))
  const notice = waitNotice(elapsed, detail)
  return <div className="operation-progress">
    {teacher && <strong className="operation-teacher">{teacher} 선생님</strong>}
    <div className="operation-line">
      <span className="operation-wheel" aria-hidden="true" />
      <span role="status">{label}</span>
      <span className="operation-time" aria-hidden="true">{elapsed}초</span>
    </div>
    {notice && <span className="operation-notice" role="status">{notice}</span>}
    {skeleton && <div className="operation-skeleton" aria-hidden="true"><i/><i/><i/></div>}
  </div>
}

export function BusyLabel({ children }: { children: string }) {
  return <span className="operation-button">{children}<span aria-hidden="true"><i/><i/><i/></span></span>
}
