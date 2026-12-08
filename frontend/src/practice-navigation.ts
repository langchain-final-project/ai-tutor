export const practiceSemesters = [
  {id:"m1-s1",label:"중1 · 1학기"}, {id:"m1-s2",label:"중1 · 2학기"},
  {id:"m2-s1",label:"중2 · 1학기"}, {id:"m2-s2",label:"중2 · 2학기"},
  {id:"m3-s1",label:"중3 · 1학기"}, {id:"m3-s2",label:"중3 · 2학기"},
] as const;
export type PracticeSemester = typeof practiceSemesters[number]["id"];
export type PracticeMode = "grades"|"concepts";
export function isPracticeSemester(value:unknown):value is PracticeSemester {
  return practiceSemesters.some(item=>item.id===value);
}
export function practiceHref(mode:PracticeMode,semester:PracticeSemester) {
  return `#practice/${mode}/${semester}`;
}
export function readPracticeLocation(hash:string,fallback:PracticeSemester="m1-s1") {
  const parts=hash.split("?")[0].replace(/^#/,"").split("/");
  const mode:PracticeMode|null=parts[0]==="practice"&&(parts[1]==="grades"||parts[1]==="concepts")?parts[1]:null;
  const token=parts[2];
  const semester=isPracticeSemester(token)?token:fallback;
  return {mode,semester,missingSemester:!!mode&&!token,invalidSemester:!!mode&&!!token&&!isPracticeSemester(token)};
}
export function savedPracticeSemester(storage:Pick<Storage,"getItem">,userId:string):PracticeSemester {
  try {const value=storage.getItem(`didgo.practice.semester.v1:${userId}`);return isPracticeSemester(value)?value:"m1-s1";}catch{return "m1-s1";}
}
export function savePracticeSemester(storage:Pick<Storage,"setItem">,userId:string,semester:PracticeSemester) {
  try {storage.setItem(`didgo.practice.semester.v1:${userId}`,semester);}catch{/* Navigation remains available without local storage. */}
}
