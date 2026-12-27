// 서버 채점·도움·학습 인정 결과를 화면 문구로 변환
import { learningCopy, learningReason } from "./learning-copy.ts";

export function tutorSessionCopy(state: {
  manuallyEnded: boolean;
  verified: boolean;
  reviewedComplete: boolean;
  solvedWithHelp: boolean;
  noticeAction?: string;
}) {
  if (state.manuallyEnded) return {
    label: learningCopy.ended, title: "학습을 마쳤어요",
    detail: "작성한 풀이를 저장했어요. 확인하지 않은 풀이는 정답으로 기록되지 않아요.",
  };
  if (state.verified) return state.solvedWithHelp
    ? { label: learningCopy.assisted, title: "잘 해결했어요!" }
    : { label: learningCopy.solo, title: "정답이에요!" };
  if (state.reviewedComplete) return { label: learningCopy.reviewed, title: learningCopy.reviewedMessage };
  if (state.noticeAction === "undetermined" || state.noticeAction === "ai_review") return {
    label: "확인 필요", title: "조금 더 확인해 볼까요?",
  };
  return null;
}

export function workWithHelp(state?: {
  learning_status?: string | null; assisted?: boolean; answer_revealed?: boolean; hint_count?: number;
}) {
  switch (state?.learning_status) {
    case "solved_without_recorded_help":
    case "independent_verified":
    case "review_verified": return false;
    case "solved_with_help": return true;
    default: return !!(state?.assisted || state?.answer_revealed || state?.hint_count);
  }
}

// 이전 세션의 진단 문구만 정리하고 해설과 학생 입력은 보존
export function tutorMessage(response: { reason?: string; message: string }) {
  switch (response.reason) {
    case "visual_assessment_ai_review": return "풀이를 저장했어요. 아직 정답인지 확인하지 못했어요.";
    case "visual_tutoring_complete": return learningCopy.reviewedMessage;
    default: return response.message;
  }
}

export function pathMessage(reason: string) {
  return learningReason(reason) ?? "";
}

// 화면과 스크린 리더 모두 검증된 판정에만 O·X 사용
const marks = {
  correct: ["맞음", "O"], "first-error": ["틀림", "X"],
  "ai-correct": ["검토 완료", "✓"], "ai-incorrect": ["다시 확인할 줄", "?"],
  review: ["확인 필요", "?"], uncertain: ["확인 필요", "?"], unreviewed: ["검토 전", "–"],
} as const;

export function lineMark(status?: string) {
  const key = status?.replace("_", "-");
  return key && Object.hasOwn(marks, key) ? marks[key as keyof typeof marks] : marks.unreviewed;
}
