import type { TutorIntent } from "../api/tutorSession"

export function tutorOperation(intent: TutorIntent, question = "") {
  switch (intent) {
    case "submit": return { label: "풀이를 검토하고 있어요", button: "확인 중", reply: false }
    case "hint": return { label: "힌트를 준비하고 있어요", button: "힌트 준비 중", reply: true }
    case "more_help": return question.trim()
      ? { label: "질문에 답변하고 있어요", button: "답변 준비 중", reply: true }
      : { label: "다음 힌트를 준비하고 있어요", button: "힌트 준비 중", reply: true }
    case "answer": return { label: "정답과 해설을 준비하고 있어요", button: "준비 중", reply: true }
  }
}

export function waitNotice(elapsedSeconds: number, detail?: string) {
  if (elapsedSeconds >= 30) return "평소보다 오래 걸리고 있어요. 결과가 도착하면 바로 보여드릴게요."
  return elapsedSeconds >= 10 ? detail : undefined
}
