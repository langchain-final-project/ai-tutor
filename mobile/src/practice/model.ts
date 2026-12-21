export const semesters = [
  { id: 'm1-s1', label: '중학교 1학년 1학기' }, { id: 'm1-s2', label: '중학교 1학년 2학기' },
  { id: 'm2-s1', label: '중학교 2학년 1학기' }, { id: 'm2-s2', label: '중학교 2학년 2학기' },
  { id: 'm3-s1', label: '중학교 3학년 1학기' }, { id: 'm3-s2', label: '중학교 3학년 2학기' },
] as const;
export type Semester = typeof semesters[number]['id'];
export type PracticeMode = 'concepts' | 'grades';
export type ExamRecord = { id: string; version?: number; questions: { id: string; choices: string[] }[] };
export type StorageValues = Record<string, string>;
export function storageKey(origin: string, user: string) { return `didgo.practice.v1:${encodeURIComponent(origin)}:${encodeURIComponent(user)}`; }
export function validRoute(hash: unknown, mode: PracticeMode, semester: Semester): hash is string {
  return typeof hash === 'string' && hash.length < 180 && new RegExp(`^#practice/${mode}/${semester}(?:/[a-zA-Z0-9.-]+){0,3}$`).test(hash);
}
export function permittedNavigation(url: string) { return url === 'about:blank' || /^https:\/\/didgo\.practice\.local\/(?:#practice\/[a-zA-Z0-9./-]+)?$/.test(url); }
export function normalizeStorage(input: unknown, exams: ExamRecord[]): StorageValues {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return {};
  const values = input as Record<string, unknown>; const result: StorageValues = {};
  for (const exam of exams) {
    const id = exam.id + (exam.version ? `-revision${exam.version}` : '');
    const key = 'didgo-exam-v1-' + id; const graded = 'didgo-exam-graded-v1-' + id;
    if (values[graded] === 'true') result[graded] = 'true';
    if (typeof values[key] !== 'string' || values[key].length > 20000) continue;
    try {
      const raw: unknown = JSON.parse(values[key]);
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) continue;
      const answers: Record<string, string> = {};
      for (const q of exam.questions) {
        const value = (raw as Record<string, unknown>)[q.id];
        if (typeof value === 'string' && value.length <= 500 && (!q.choices.length || /^\d$/.test(value) && Number(value) < q.choices.length)) answers[q.id] = value;
      }
      result[key] = JSON.stringify(answers);
    } catch { /* 손상된 답안이 있어도 연습 계속 */ }
  }
  return result;
}

/** 일부 시험지나 채점 상태의 유실을 막기 위해 브리지에서 받은 변경 내용 전체를 한 번에 검증 */
export function mergePracticeUpdate(previous: StorageValues, input: unknown, exams: ExamRecord[]): StorageValues | null {
  const update = normalizeStorage(input, exams);
  const keys = Object.keys(update);
  if (!keys.length || keys.length !== Object.keys(input as object).length) return null;
  for (const key of keys) {
    if (key.startsWith('didgo-exam-graded-v1-')) continue;
    const submitted = JSON.parse((input as StorageValues)[key]);
    const valid = JSON.parse(update[key]);
    if (Object.keys(submitted).length !== Object.keys(valid).length) return null;
    const old = JSON.parse(previous[key] ?? '{}');
    // 직접 지운 답은 빈 값으로 반영하고 누락된 항목은 기존 값 유지
    update[key] = JSON.stringify({ ...old, ...valid });
  }
  return { ...previous, ...update };
}
