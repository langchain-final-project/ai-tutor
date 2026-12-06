import type { OcrReview, ReviewedSections } from "../adminOcrApi";

export const reviewFields = [
  { key: "body", label: "본문·선택지·수식", heading: "[본문과 선택지]", rows: 9 },
  { key: "table", label: "표: 행·열 구조와 각 칸의 내용", heading: "[표]", rows: 5 },
  { key: "visual", label: "도형·각·수직선·그래프·그림 조건", heading: "[그림에 표시된 정보]", rows: 8 },
  { key: "unreadable", label: "판독 불가·미확정 정보", heading: "[판독 불가]", rows: 4 },
] as const;

export function initialReviewSections(review: OcrReview): ReviewedSections {
  if (review.reviewed_sections) return { ...review.reviewed_sections };
  return {
    body: review.reviewed_body ?? review.confirmed_equation ?? review.recognized_equation ?? "",
    table: review.recognized_sections?.table ?? "",
    visual: review.recognized_sections?.visual ?? "",
    unreadable: review.recognized_sections?.unreadable ?? "",
  };
}

export function fullReviewText(sections: ReviewedSections): string {
  return reviewFields.map(({ key, heading }) => `${heading}\n${sections[key]}`).join("\n\n");
}

export function completeReview(sections: ReviewedSections): boolean {
  return reviewFields.every(({ key }) => sections[key].trim().length > 0)
    && fullReviewText(sections).length <= 24000;
}
