import { createLearningRecordsApi } from '../learning/api.ts';
import { ApiError, ConnectionError, type createApi } from '../api/client.ts';
import type { BankPracticeOpening, LearningAvailability, LearningPath, TutorSnapshot, TutorTargetPreview, TutorTurn, TutorWorkPhoto } from './types';

export type PhotoAsset = { uri: string; width: number; height: number; fileName?: string | null; mimeType?: string | null; fileSize?: number };
export type Submission = {
  id: number; input_kind: 'text' | 'photo'; review_status: string;
  latest_input: { version_number: number; content_text: string; confirmed_at: string | null } | null;
  photo_quality?: { warnings: { code: string; message: string }[]; retake_required: boolean };
};
export type OcrJob = { id: string; status: 'queued' | 'running' | 'completed' | 'failed'; error_message: string | null };
type Transport = Pick<ReturnType<typeof createApi>, 'get' | 'post' | 'upload' | 'photo'>;
const idPath = (id: number) => {
  if (!Number.isSafeInteger(id) || id < 1) throw new Error('Invalid record ID');
  return String(id);
};
type PhotoFileReader = (asset: PhotoAsset) => Blob | Promise<Blob>;
async function readPhotoFile(asset: PhotoAsset): Promise<Blob> {
  const { File } = await import('expo-file-system');
  const file = new File(asset.uri);
  if (!file.exists) throw new Error('선택한 사진을 읽을 수 없어요. 사진을 다시 선택해 주세요.');
  if (file.size > 30 * 1024 * 1024) throw new Error('사진은 30MB 이하로 선택해 주세요.');
  return file;
}
export async function photoBody(asset: PhotoAsset, field: 'files' | 'file', readFile: PhotoFileReader = readPhotoFile) {
  if (!asset.uri || (asset.fileSize ?? 0) > 30 * 1024 * 1024) throw new Error('사진은 30MB 이하로 선택해 주세요.');
  const file = await readFile(asset);
  if ('exists' in file && file.exists === false) throw new Error('사진 파일을 찾지 못했어요. 다시 선택하거나 촬영해 주세요.');
  if (file.size > 30 * 1024 * 1024) throw new Error('사진은 30MB 이하로 선택해 주세요.');
  const form = new FormData();
  form.append(field, file, asset.fileName || 'problem.jpg');
  return form;
}
// The submission endpoint reviews a whole confirmed input, never a chosen
// subquestion or generated exercise. The server verifies the exact input key.
export function canRetryType(snapshot: TutorSnapshot | null) {
  const status = snapshot?.type_match?.crosscheck?.status;
  if (!snapshot?.is_current || !status || status === 'agreed' || status === 'corrected' ||
      snapshot.input_kind !== 'photo' || snapshot.learning_context || snapshot.pending_request ||
      snapshot.attempt_mode === 'independent' || snapshot.attempt_mode === 'review' ||
      snapshot.target_selection?.status === 'selection_required') return false;
  const source = snapshot.source_text.trim();
  const target = (snapshot.target_input_text ?? snapshot.target_text).trim();
  return !!target && (target === source || target === source.split('[사진에서 확인한 조건]')[0].trim());
}

export function createQuestionApi(api: Transport, readFile: PhotoFileReader = readPhotoFile) {
  return {
    async retryType(snapshot: TutorSnapshot, signal?: AbortSignal) {
      if (!canRetryType(snapshot)) throw new ApiError(409, null);
      const session = () => api.get<TutorSnapshot>(`/tutor-sessions/${idPath(snapshot.id)}`, signal);
      // Another device may already have reclassified this version. Avoid a second model call.
      const current = await session();
      if (current.submission_id !== snapshot.submission_id || current.input_version_number !== snapshot.input_version_number ||
          !current.is_current || current.revision !== snapshot.revision) throw new ApiError(409, null);
      if (!canRetryType(current)) return current;
      await api.post(`/submissions/${idPath(current.submission_id)}/type-match`,
        { expected_version_number: current.input_version_number }, signal);
      return session();
    },
    createText: (text: string, signal?: AbortSignal) => api.post<Submission>('/submissions/text', { content_text: text }, signal, 30000),
    upload: async (asset: PhotoAsset, signal?: AbortSignal) => api.upload<Submission>('/submissions/photo', await photoBody(asset, 'files', readFile), signal),
    submission: (id: number, signal?: AbortSignal) => api.get<Submission>(`/submissions/${idPath(id)}`, signal),
    confirm: (submission: Submission, text: string, signal?: AbortSignal) => {
      if (!submission.latest_input) throw new Error('먼저 문제를 인식하거나 입력해 주세요.');
      return api.post<Submission>(`/submissions/${idPath(submission.id)}/confirm`, {
        content_text: text, expected_version_number: submission.latest_input.version_number,
      }, signal);
    },
    startOcr: (id: number, signal?: AbortSignal) => api.post<OcrJob>(`/submissions/${idPath(id)}/ocr`, {}, signal, 30000),
    ocr: (id: string, signal?: AbortSignal) => api.get<OcrJob>(`/ocr-jobs/${encodeURIComponent(id)}`, signal),
    targets: (id: number, signal?: AbortSignal) => api.get<TutorTargetPreview>(`/submissions/${idPath(id)}/tutor-targets`, signal),
    start: (submission: Submission, target: string, choiceId?: string, signal?: AbortSignal) => {
      if (!submission.latest_input?.confirmed_at) throw new Error('문제 내용을 먼저 확인해 주세요.');
      return api.post<TutorSnapshot>(`/submissions/${idPath(submission.id)}/tutor-sessions`, {
        expected_input_version_number: submission.latest_input.version_number, target_text: target,
        subject: 'mathematics', ...(choiceId && { target_choice_id: choiceId }),
      }, signal);
    },
    async sessions(signal?: AbortSignal) {
      return (await createLearningRecordsApi(api).list(signal)).sessions;
    },
    session: (id: number, signal?: AbortSignal) => api.get<TutorSnapshot>(`/tutor-sessions/${idPath(id)}`, signal),
    turn: (id: number, body: TutorTurn, signal?: AbortSignal) => api.post<TutorSnapshot>(`/tutor-sessions/${idPath(id)}/turns`, body, signal),
    async workPhoto(id: number, asset: PhotoAsset, revision: number, signal?: AbortSignal) {
      const data = await api.upload<TutorWorkPhoto>(`/tutor-sessions/${idPath(id)}/work-photo?expected_revision=${revision}`, await photoBody(asset, 'file', readFile), signal);
      if (!Array.isArray(data?.lines) || !data.lines.length) throw new ConnectionError('읽을 풀이를 찾지 못했어요. 다른 사진을 선택하거나 직접 입력해 주세요.');
      if ((data.session_revision ?? revision) !== revision) throw new ApiError(409, '풀이 상태가 바뀌었어요. 최신 상태에서 다시 읽어 주세요.');
      return data;
    },
    photo: (id: number, signal?: AbortSignal) => api.photo(`/submissions/${idPath(id)}/photo?corrected=true&selected=true`, signal),
    path: (id: number, signal?: AbortSignal) => api.get<LearningPath>(`/tutor-sessions/${idPath(id)}/learning-path`, signal),
    availability: (id: number, signal?: AbortSignal) => api.get<LearningAvailability>(`/tutor-sessions/${idPath(id)}/learning-availability`, signal),
    openBank: (id: number, questionId: string, signal?: AbortSignal) =>
      api.post<{submission_id: number; session_id?: number; review_required?: boolean}>(
        `/tutor-sessions/${idPath(id)}/bank-recommendations/${encodeURIComponent(questionId)}/open`, {start_tutor: true}, signal),
    async learning(id: number, signal?: AbortSignal) {
      const [path, availability] = await Promise.all([
        api.get<LearningPath>(`/tutor-sessions/${idPath(id)}/learning-path`, signal).catch(error => {
          if (error instanceof ApiError && error.status === 404) return null;
          throw error;
        }),
        api.get<LearningAvailability>(`/tutor-sessions/${idPath(id)}/learning-availability`, signal),
      ]);
      return { path, availability };
    },
    openBankRecommendation: (id: number, questionId: string, signal?: AbortSignal) =>
      api.post<BankPracticeOpening>(`/tutor-sessions/${idPath(id)}/bank-recommendations/${encodeURIComponent(questionId)}/open`, { start_tutor: true }, signal),
    startPath: (id: number, signal?: AbortSignal) => api.post<LearningPath>(`/tutor-sessions/${idPath(id)}/learning-path`, {}, signal),
    next: (path: LearningPath, signal?: AbortSignal) => api.post<LearningPath>(`/learning-paths/${idPath(path.id)}/next`, { expected_revision: path.revision }, signal),
  };
}
export function questionMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return '로그인이 만료됐어요. 다시 로그인해 주세요.';
    if (error.status === 409) return '저장된 상태가 달라졌어요. 작성한 내용은 유지했으니 최신 기록을 확인해 주세요.';
    if (error.status === 404) return '문제 기록을 찾을 수 없어요. 기존 서버가 켜져 있는지 확인해 주세요.';
    if (error.status === 413) return '사진 용량이 커요. 30MB 이하의 사진을 선택해 주세요.';
    const detail = error.detail;
    if (typeof detail === 'string') return detail;
    if (detail && typeof detail === 'object' && 'message' in detail && typeof detail.message === 'string') return detail.message;
    if (error.status === 422) return '문제 내용과 사진, 풀이 입력을 다시 확인해 주세요.';
    if (error.status >= 500) return '인식·풀이 서버의 응답을 받지 못했어요. 잠시 후 다시 시도해 주세요.';
  }
  if (error instanceof Error) return error.message;
  return '응답을 확인하지 못했어요. 다시 시도해 주세요.';
}
