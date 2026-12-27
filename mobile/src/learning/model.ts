import type { LearningPath, TutorSnapshot } from '../question/types';
import { createLearningReport } from '../../../frontend/src/learning-report.ts';
export { formatRecordDate, recordTimestamp, dateKey, weekDays } from '../../../frontend/src/learning-dates.ts';
export type { SemesterFilter, Evidence, Recommendation } from '../../../frontend/src/learning-report.ts';

const report = createLearningReport<TutorSnapshot, LearningPath>();
export const { learningHistory, recommendation, semesterOf, scopeLabel, titleOf, originalSessions, questionHistory, questionedTypes, notes, performance,
  independentSuccess, completedActivities, weekSummary, growthCards, storedSolution } = report;
export type Growth = ReturnType<typeof growthCards>[number];
