import type { LearningPath } from './api/learningPath';
import type { TutorSnapshot } from './api/tutorSession';
import { createLearningReport } from './learning-report.ts';
export { formatRecordDate, recordTimestamp, dateKey, weekDays } from './learning-dates.ts';
export type { SemesterFilter, Evidence, Recommendation } from './learning-report.ts';

const report = createLearningReport<TutorSnapshot, LearningPath>();
export const { learningHistory, recommendation, semesterOf, scopeLabel, titleOf, originalSessions, questionHistory, questionedTypes, notes, performance,
  independentSuccess, completedActivities, weekSummary, growthCards, storedSolution } = report;
export type Growth = ReturnType<typeof growthCards>[number];
