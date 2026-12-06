import { ApiError, send } from "./auth";
import type { OcrCorrectionDocument, OcrSource, OcrCorrectionHistory } from "./types/adminOcrDocument";

export type OcrReview = {
  review_id: string;
  created_at: string;
  original_filename: string;
  student_name: string | null;
  recognized_equation: string | null;
  confirmed_equation: string | null;
  version_number: number | null;
  confirmed_at: string | null;
  is_modified: boolean | null;
  has_student_edit: boolean;
  status: "pending";
  failure_code: string | null;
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
export type OcrReviewPage = { items: OcrReview[]; next_cursor: string | null };
export type ModifiedFilter = "all" | "modified" | "unchanged";
export type OcrSearch = { name: string; dateFrom: string; dateTo: string; sort: "newest" | "oldest" };
export const initialOcrSearch: OcrSearch = { name: "", dateFrom: "", dateTo: "", sort: "newest" };

async function read<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await send(path, { signal });
  if (!response.ok) throw new ApiError(response.status, null);
  return response.json() as Promise<T>;
}

export function listOcrReviews(filter: ModifiedFilter, cursor: string | null, signal: AbortSignal, search: OcrSearch) {
  const query = new URLSearchParams();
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
