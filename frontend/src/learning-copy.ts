// 웹·앱과 내장 튜터에서 학습 안내 문구 공유
export const learningCopy = {
  ended: '튜터링 종료',
  solo: '혼자 해결',
  assisted: '도움받아 해결',
  reviewed: '풀이 검토 완료',
  reviewedMessage: '풀이를 검토했어요.',
  limited: '최근 기록 100개만 표시해요.',
  firstTry: '처음부터 혼자 맞힌 새 문제',
  firstTryDetail: '같은 유형의 새 문제를 힌트나 정답을 보지 않고 한 번에 맞힌 기록이에요.',
  weeklyFirstTry: (count: number) => `이번 주 처음부터 혼자 맞힌 새 문제 ${count}개`,
  reviewTotals: (count: number) => '복습 완료는 도움을 받았어도 따로 세요.' +
    (count ? ` 그중 ${count}문제는 도움을 받았어요.` : ''),
  learningDetail: '그때 쓴 풀이 보기',
} as const;

// 이전 응답의 고정 문구만 제거하고 추천 이유와 난이도 조건 보존
export function learningReason(text?: string) {
  return text?.replace(/^이번 풀이의 AI 검토는 독립 성공이나 복습 완료로 세지 않아요\.\s*/,
    '이번 풀이는 혼자 푼 문제나 복습 완료 기록에 포함되지 않아요. ').trim();
}
