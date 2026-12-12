import { studyOrigin, type StudyOrigin } from "./web-study-navigation";
import { levelTestItemToken, levelTestRoundHref, levelTestRouteToken } from "./level-test-api";
// 팀의 개념 화면이 사용하는 단원 경로를 concept_id에서 찾는다.
const lessons: Record<string, [string, number[][]][]> = {
  "m1.s1.u01": [["u01", [[1, 21]]]],
  "m1.s1.u02": [["u02", [[1, 24]]]],
  "m1.s1.u03": [["u03", [[1, 28]]]],
  "m1.s1.u04": [["u04-coordinates", [[1, 5]]], ["u04-proportions", [[6, 13]]]],
  "m1.s2.u05": [["u05-basic", [[1, 18], [34, 40]]], ["u05-construction", [[19, 33], [41, 46]]]],
  "m1.s2.u06": [["u06-polygons", [[1, 9]]], ["u06-circles", [[10, 16]]]],
  "m1.s2.u07": [["u07-solids", [[1, 8], [21]]], ["u07-measurement", [[9, 20]]]],
  "m1.s2.u08": [["u08", [[1, 7]]]],
  "m2.s1.u01": [["m2-u01", [[1, 7]]]],
  "m2.s1.u02": [["m2-u02", [[1, 12]]]],
  "m2.s1.u03": [["m2-u03", [[1, 12]]]],
  "m2.s1.u04": [["m2-u04", [[1, 20]]]],
  "m2.s1.u05": [["m2-u05", [[1, 14]]]],
  "m2.s2.u06": [["m2-u06-triangles", [[1, 13]]], ["m2-u06-quadrilaterals", [[14, 25]]]],
  "m2.s2.u07": [["m2-u07", [[1, 19]]]],
  "m2.s2.u08": [["m2-u08", [[1, 13]]]],
  "m2.s2.u09": [["m2-u09-counting", [[1, 11]]], ["m2-u09-probability", [[12, 20]]]],
  "m3.s1.u01": [["m3-u01-roots", [[1, 12]]], ["m3-u01-calculation", [[13, 23]]]],
  "m3.s1.u02": [["m3-u02", [[1, 24]]]],
  "m3.s1.u03": [["m3-u03", [[1, 14]]]],
  "m3.s1.u04": [["m3-u04", [[1, 18]]]],
  "m3.s2.u05": [["m3-u05-ratios", [[1, 10]]], ["m3-u05-applications", [[11, 18]]]],
  "m3.s2.u06": [["m3-u06-lines", [[1, 7]]], ["m3-u06-angles", [[8, 17]]]],
  "m3.s2.u07": [["m3-u07-dispersion", [[1, 9]]], ["m3-u07-scatter", [[10, 16]]]],
};

function conceptLocation(conceptId: string) {
  const match = /^(m[1-3]\.s[12]\.u\d{2})\.c(\d+)$/.exec(conceptId);
  if (!match) return null;
  const [, unit, index] = match;
  const number = Number(index);
  const lesson = lessons[unit]?.find(([, ranges]) =>
    ranges.some(([first, last = first]) => number >= first && number <= last));
  return lesson ? `#practice/concepts/${unit.slice(0, 5).replace(".", "-")}/${lesson[0]}/${conceptId}` : null;
}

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
