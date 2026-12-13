import type { PhotoAsset } from './api';
import { emptyDraft, validPhotoAsset, type QuestionDraft } from './state.ts';

type PickerResult = { canceled: boolean; assets: PhotoAsset[] | null } | { code: string; message?: string } | null;

export function selectedProblemPhoto(previous: QuestionDraft, photo: PhotoAsset): QuestionDraft {
  if (!validPhotoAsset(photo)) throw new Error('사진을 읽지 못했어요. 30MB 이하의 사진을 다시 선택해 주세요.');
  return { ...emptyDraft(), origin: previous.origin, mode: 'photo', photoAsset: photo };
}

export async function recoverProblemPhoto(draft: QuestionDraft, pending: () => Promise<PickerResult>, now = Date.now()) {
  // Only consume a native pending result for this signed-in account's own problem picker.
  if (draft.photoRequestedAt === undefined) return draft;
  const recovered = { ...draft, photoRequestedAt: undefined, photoRecovered: true };
  if (now - draft.photoRequestedAt > 15 * 60 * 1000 || now < draft.photoRequestedAt) {
    return { ...recovered, photoRecoveryNotice: '사진 촬영에서 돌아왔어요. 오래된 촬영 결과는 다시 선택해 주세요.' };
  }
  try {
    const result = await pending();
    if (result && 'code' in result) throw new Error(result.message || result.code);
    if (result?.canceled) return recovered;
    const photo = result?.assets?.[0];
    if (!photo) throw new Error('No pending photo');
    return { ...selectedProblemPhoto(draft, photo), photoRecovered: true };
  } catch {
    return { ...recovered, photoRecoveryNotice: '촬영한 사진을 복구하지 못했어요. 사진을 다시 선택하거나 촬영해 주세요.' };
  }
}
