import type { ExamRecord, Semester } from './model';
export type PracticeContent = { data: Record<string, unknown>; assets: Record<string, string> };
export function loadContent(semester: Semester): PracticeContent {
  switch (semester) {
    case 'm1-s1': return require('./generated/m1-s1.json');
    case 'm1-s2': return require('./generated/m1-s2.json');
    case 'm2-s1': return require('./generated/m2-s1.json');
    case 'm2-s2': return require('./generated/m2-s2.json');
    case 'm3-s1': return require('./generated/m3-s1.json');
    case 'm3-s2': return require('./generated/m3-s2.json');
  }
}
export function contentExams(content: PracticeContent): ExamRecord[] { return Object.entries(content.data).filter(([key]) => key.endsWith('_exams.json')).flatMap(([, value]) => value as ExamRecord[]); }
