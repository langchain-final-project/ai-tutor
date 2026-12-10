import { ApiError, send } from "./auth";
import type { OcrCorrectionDocument, OcrSource, OcrCorrectionHistory } from "./types/adminOcrDocument";
import type { UnitTypeMatch } from "./api/problemOcr";

export type OcrReview = {
  review_id: string;
  candidate_status?: "unclassified" | "classified" | null;
  type_match?: UnitTypeMatch | null;
  created_at: string;
  original_filename: string;
  student_name: string | null;
  recognized_equation: string | null;
  confirmed_equation: string | null;
  version_number: number | null;
  confirmed_at: string | null;
  is_modified: boolean | null;
  has_student_edit: boolean;
  status: "pending" | "failed";
  failure_code: string | null;
  recognized_sections?: OcrSections | null;
  ocr_training_available?: boolean;
  reviewed_sections?: ReviewedSections | null;
  reviewed_sample?: Pick<OcrTrainingSampleResult, "sample_id" | "status" | "target_scope"> | null;
  reviewed_body?: string | null;
  ocr_model_attempts?: {
    ocr_result_id: number;
    provider: string;
    model: string;
    status: "completed" | "failed";
    finish_reasons: string[];
    issues: string[];
    text: string;
  }[];
  admin_corrected_text: string | null;
  admin_revision: number;
  admin_corrected_at: string | null;
  admin_corrected_by: string | null;
  admin_correction_stale: boolean;
  ocr_source?: OcrSource | null;
  ocr_source_is_student_basis?: boolean;
  ocr_attempts?: OcrSource[];
  ocr_document?: OcrCorrectionDocument | null;
  admin_correction_document?: OcrCorrectionDocument | null;
  admin_correction_history?: OcrCorrectionHistory[];
  admin_ocr_source_stale?: boolean;
};
export type OcrSections = { body: string | null; table: string | null; visual: string | null; unreadable: string | null };
export type ReviewedSections = { [K in keyof OcrSections]: string };
export type OcrReviewPage = { items: OcrReview[]; next_cursor: string | null };
export type ModifiedFilter = "all" | "modified" | "unchanged";
export type OcrSearch = { name: string; dateFrom: string; dateTo: string; sort: "newest" | "oldest" };
export const initialOcrSearch: OcrSearch = { name: "", dateFrom: "", dateTo: "", sort: "newest" };

async function read<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await send(path, { signal });
  if (!response.ok) throw new ApiError(response.status, null);
  return response.json() as Promise<T>;
}

export function listOcrReviews(filter: ModifiedFilter, cursor: string | null, signal: AbortSignal, search: OcrSearch, candidatesOnly = false) {
  const query = new URLSearchParams();
  if (candidatesOnly) query.set("candidate_status", "unclassified");
  if (filter !== "all") query.set("modified", String(filter === "modified"));
  if (cursor) query.set("cursor", cursor);
  if (search.name.trim()) query.set("q", search.name.trim());
  if (search.dateFrom) query.set("date_from", search.dateFrom);
  if (search.dateTo) query.set("date_to", search.dateTo);
  query.set("sort", search.sort);
  return read<OcrReviewPage>(`/admin/ocr-reviews?${query}`, signal);
}

export function getOcrReview(id: string, signal: AbortSignal) {
  return read<OcrReview>(`/admin/ocr-reviews/${encodeURIComponent(id)}`, signal);
}

export async function saveOcrReview(id: string, body: {
  content_text: string;
  expected_version_number: number | null;
  expected_admin_revision: number;
  correction_document?: OcrCorrectionDocument;
  expected_ocr_result_id?: string | null;
}): Promise<OcrReview> {
  const response = await send(`/admin/ocr-reviews/${encodeURIComponent(id)}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, result?.detail);
  return result as OcrReview;
}

export async function readOcrReviewPhoto(id: string, signal: AbortSignal) {
  const response = await send(`/admin/ocr-reviews/${encodeURIComponent(id)}/photo`, { signal });
  if (!response.ok) throw new ApiError(response.status, null);
  return response.blob();
}


export type OcrTrainingSampleResult = {
  sample_id: string;
  status: "draft" | "queued" | "trained" | "withdrawn";
  created: boolean;
  target_scope: "qwen_body_equations_choices" | "hybrid_full_transcription";
  training_started: false;
};

export async function addOcrTrainingSample(
  reviewId: string,
  expectedVersionNumber: number,
  finalText: string | ReviewedSections,
  signal?: AbortSignal,
  expectedReviewSampleId: string | null = null,
): Promise<OcrTrainingSampleResult> {
  return writeReview(reviewId, "training-samples", {
    expected_version_number: expectedVersionNumber,
    ...(typeof finalText === "string" ? { final_text: finalText } : {
      reviewed_sections: finalText,
      expected_review_sample_id: expectedReviewSampleId,
    }),
  }, signal);
}

export function saveOcrReviewedSections(
  reviewId: string,
  expectedVersionNumber: number,
  sections: ReviewedSections,
  signal?: AbortSignal,
  expectedReviewSampleId: string | null = null,
): Promise<OcrTrainingSampleResult> {
  return writeReview(reviewId, "reviewed-sections", {
    expected_version_number: expectedVersionNumber,
    reviewed_sections: sections,
    expected_review_sample_id: expectedReviewSampleId,
  }, signal);
}

async function writeReview(
  reviewId: string,
  action: "training-samples" | "reviewed-sections",
  body: object,
  signal?: AbortSignal,
): Promise<OcrTrainingSampleResult> {
  const response = await send(
    `/admin/ocr-reviews/${encodeURIComponent(reviewId)}/${action}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    },
  );

  const payload = await response.json().catch(() => null);

  if (!response.ok) {
    const error = new ApiError(response.status, payload?.detail);

    error.message =
      response.status === 401
        ? "로그인 세션이 끝났습니다. 다시 로그인해 주세요."
        : response.status === 403
          ? "관리자 권한이 필요합니다."
          : typeof payload?.detail === "string"
            ? payload.detail
            : "검수본을 저장하지 못했습니다. 네 항목의 내용과 글자 수를 확인해 주세요.";

    throw error;
  }

  if (
    !payload ||
    typeof payload.sample_id !== "string" ||
    typeof payload.created !== "boolean" ||
    !["draft", "queued", "trained", "withdrawn"].includes(payload.status) ||
    !["qwen_body_equations_choices", "hybrid_full_transcription"].includes(payload.target_scope) ||
    payload.training_started !== false
  ) {
    throw new Error("학습 자료 저장 응답을 확인하지 못했습니다.");
  }

  return payload as OcrTrainingSampleResult;
}
