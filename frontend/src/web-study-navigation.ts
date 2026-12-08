export type StudyOrigin = "today" | "continue" | "learning";
export function studyOrigin(value: string | null | undefined): StudyOrigin | undefined {
  return value === "today" || value === "continue" || value === "learning" ? value : undefined;
}
export function studyListHref(origin?: StudyOrigin) {
  return origin === "learning" ? "#history/analysis" : origin === "today" ? "#home/today" : origin === "continue" ? "#home/continue" : "#home";
}
export function studyTutorHref(sessionId: number, origin?: StudyOrigin) {
  if (!Number.isSafeInteger(sessionId) || sessionId < 1) throw new Error("Invalid session ID");
  return `#tutor/${sessionId}${origin ? `?origin=${origin}` : ""}`;
}
