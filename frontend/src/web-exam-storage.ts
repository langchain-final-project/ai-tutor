// 소유자가 없는 이전 답안은 로그인 계정에 자동 연결하지 않고 별도 보존
export function webExamStorageId(id:string,userId?:string) {
  return userId ? `account:${encodeURIComponent(userId)}:${id}` : id;
}

// 오프라인 앱의 WebView도 같은 저장 인터페이스 사용
// 저장 실패 시 이전 답안지가 채점 완료로 표시되지 않도록 답안부터 저장
export function saveExamAnswers(store: Pick<Storage, 'setItem' | 'getItem'>, storageId: string, answers: Record<string, string>, graded: boolean) {
  const key = 'didgo-exam-v1-' + storageId;
  const raw = store.getItem(key);
  let sheet = answers;
  if (raw !== null) {
    let previous: unknown;
    try { previous = JSON.parse(raw); } catch { /* 손상된 답안은 교체 전 백업 */ }
    if (!previous || typeof previous !== 'object' || Array.isArray(previous) ||
        Object.values(previous).some(value => typeof value !== 'string')) {
      store.setItem(key + ':recovery', raw);
    } else {
      // 일시적인 읽기 실패에 대비해 빠진 답만 기존 답안에서 복원하고 직접 지운 값은 유지
      sheet = { ...previous, ...answers };
    }
  }
  store.setItem(key, JSON.stringify(sheet));
  if (graded) store.setItem('didgo-exam-graded-v1-' + storageId, 'true');
  return sheet;
}
