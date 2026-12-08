import type { HomeStudyItem } from "./student-home-model";
type Storage = { getItem(key: string): string | null };
export function localStudyDraft(storage: Storage, userId: string): HomeStudyItem | null {
  if (!userId) return null;
  try {
    const prefix = `didgo:tutor:${userId}:new`;
    const raw = storage.getItem(prefix + ":entry");
    let value: Record<string, unknown> = {};
    try { const parsed = raw ? JSON.parse(raw) : null; if (parsed && typeof parsed === "object") value = parsed; } catch { /* A saved photo can still be resumed. */ }
    const question = typeof value.question === "string" ? value.question.slice(0,10000).trim() : "";
    const photo = storage.getItem(prefix + ":photo");
    const photoId = photo && /^[1-9]\d*$/.test(photo) && Number.isSafeInteger(Number(photo)) ? Number(photo) : null;
    if (value.mode !== "text" && photoId) return {key:"local-draft",title:"확인 중인 문제 사진",text:"선택한 사진과 저장된 문제 내용을 이어서 확인할 수 있어요.",stage:"문제 내용 확인",localDraft:true};
    if (question) return {key:"local-draft",title:"작성 중인 문제",text:question,stage:value.reviewingInput === true ? "문제 내용 확인" : "수식 입력 중",localDraft:true};
    return null;
  } catch { return null; }
}
