import { useEffect, useState } from "react";
import { getOcrReview, listOcrReviews, readOcrReviewPhoto, initialOcrSearch } from "./adminOcrApi";
import type { ModifiedFilter, OcrReview, OcrReviewPage } from "./adminOcrApi";
import { adminError } from "./adminMemberApi";
import { AdminOcrReviewList } from "./AdminOcrReviewList";
import { AdminOcrReviewDetail } from "./AdminOcrReviewDetail";
import "./admin-ocr-review.css";

export function AdminOcrReview() {
  const [filter, setFilter] = useState<ModifiedFilter>("all");
  const [search, setSearch] = useState(initialOcrSearch);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [page, setPage] = useState<OcrReviewPage | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [review, setReview] = useState<OcrReview | null>(null);
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [photoError, setPhotoError] = useState("");
  const [retry, setRetry] = useState(0);
  const [photoRetry, setPhotoRetry] = useState(0);
  const cursor = cursors.at(-1) ?? null;

  useEffect(() => {
    if (selectedId) return;
    const controller = new AbortController();
    setLoading(true); setError(""); setPage(null);
    listOcrReviews(filter, cursor, controller.signal, search).then((result) => {
      if (!controller.signal.aborted) setPage(result);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setError(adminError(error, "목록을 불러오지 못했어요."));
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [filter, cursor, selectedId, retry, search]);

  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    setReview(null); setError(""); setLoading(true);
    getOcrReview(selectedId, controller.signal).then((result) => {
      if (!controller.signal.aborted) setReview(result);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setError(adminError(error, "문제 내용을 불러오지 못했어요."));
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [selectedId, retry]);

  useEffect(() => {
    setImageUrl(null); setPhotoError("");
    if (!selectedId) return;
    const controller = new AbortController();
    let url: string | null = null;
    readOcrReviewPhoto(selectedId, controller.signal).then((blob) => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(blob); setImageUrl(url);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setPhotoError(adminError(error, "원본 사진을 불러오지 못했어요."));
    });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [selectedId, photoRetry]);

  return <div className="admin-ocr">
    {error && <div role="alert"><p>{error}</p><button type="button" onClick={() => setRetry((value) => value + 1)}>다시 시도</button></div>}
    {selectedId ? <>
      {loading && <p role="status">문제를 불러오고 있어요.</p>}
      {review?.review_id === selectedId ? <AdminOcrReviewDetail key={selectedId} review={review} imageUrl={imageUrl}
        onSaved={setReview}
        photoError={photoError} onRetryPhoto={() => setPhotoRetry((value) => value + 1)} onBack={() => setSelectedId(null)} />
        : <button type="button" onClick={() => setSelectedId(null)}>문제 목록으로</button>}
    </> : <AdminOcrReviewList page={page} filter={filter} search={search} loading={loading} previous={cursors.length > 1}
      onSearch={(value) => { setSearch(value); setCursors([null]); setRetry((value) => value + 1); }}
      onFilter={(value) => { setFilter(value); setCursors([null]); }}
      onOpen={setSelectedId} onPrevious={() => setCursors((values) => values.slice(0, -1))}
      onNext={() => { if (page?.next_cursor) setCursors((values) => [...values, page.next_cursor]); }} />}
  </div>;
}
