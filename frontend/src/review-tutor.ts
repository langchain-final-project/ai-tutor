import { tutorApi, type TutorTargetChoice, type TutorTypeOption } from "./api/tutorSession"
import type { Submission } from "./api/problemOcr"

// Always re-read the confirmed version before starting; editing cannot silently reuse an old choice.
export async function openReviewedTutor(
  submission: Submission, selected: TutorTargetChoice | null, signal?: AbortSignal,
  api: Pick<typeof tutorApi, "targets" | "start"> = tutorApi,
  type: TutorTypeOption | null = null,
) {
  const latest = submission.latest_input
  if (!latest?.confirmed_at) throw new Error("인식한 문제 내용을 먼저 확인해 주세요.")
  const preview = await api.targets(submission.id, signal)
  if (preview.submission_id !== submission.id || preview.input_version_number !== latest.version_number) {
    throw new Error("문제 내용이 변경되었습니다. 최신 내용을 확인해 주세요.")
  }
  if (preview.status === "selection_required") {
    const choice = preview.choices.find(choice => choice.id === selected?.id && choice.target_text === selected.target_text)
    if (!choice) throw new Error("이번에 풀 소문항을 다시 선택해 주세요.")
    return api.start(submission.id, latest.version_number, choice.target_text, signal, { choiceId: choice.id, ...(type && { type }) })
  }
  if (selected) throw new Error("문제 구성이 바뀌었습니다. 풀 대상을 다시 확인해 주세요.")
  return type ? api.start(submission.id, latest.version_number, latest.content_text, signal, { type })
    : api.start(submission.id, latest.version_number, latest.content_text, signal)
}
