import { studyOrigin, type StudyOrigin } from "./web-study-navigation";
import { levelTestItemToken, levelTestRoundHref, levelTestRouteToken } from "./level-test-api";
import { conceptLocation } from "./concept-location";

export function tutorConceptHref(conceptId: string, sessionId: number, origin?: StudyOrigin) {
  if (!Number.isSafeInteger(sessionId) || sessionId < 1) return null;
  const target = conceptLocation(conceptId);
  const context = studyOrigin(origin);
  return target ? `${target}/${sessionId}${context ? `?origin=${context}` : ""}` : null;
}

export function levelTestConceptHref(conceptId: string, roundId: string, itemId: string) {
  const target = conceptLocation(conceptId);
  if (!target || !levelTestRouteToken(roundId) || !levelTestItemToken(itemId)) return null;
  const params = new URLSearchParams({ round: roundId, item: itemId });
  return `${target}/level-test?${params}`;
}

export function levelTestReturnHref(params: URLSearchParams) {
  const round = levelTestRouteToken(params.get("round")), item = levelTestItemToken(params.get("item"));
  return round ? levelTestRoundHref(round) + (item ? `?item=${encodeURIComponent(item)}` : "") : undefined;
}
