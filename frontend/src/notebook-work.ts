import type { Step } from "./api/solutionFlow";

export function alignNotebookLines(previous: Step[], incoming: Pick<Step, "text" | "state">[], pageId: string,
  newId: () => string = () => crypto.randomUUID()) {
  const prefix = `ink-${pageId}-`;
  const old = previous.filter(step => step.id.startsWith(prefix));
  const equal = (i: number, j: number) => old[i].text.trim() === incoming[j].text.trim() && old[i].state === incoming[j].state;
  const dp = Array.from({length: old.length + 1}, () => Array(incoming.length + 1).fill(0));
  for (let i = old.length - 1; i >= 0; i--) for (let j = incoming.length - 1; j >= 0; j--)
    dp[i][j] = equal(i,j) ? dp[i+1][j+1] + 1 : Math.max(dp[i+1][j], dp[i][j+1]);
  const matches: [number,number][] = [];
  let i=0,j=0;
  while(i<old.length && j<incoming.length) {
    if(equal(i,j)) {matches.push([i++,j++]);}
    else if(dp[i+1][j]>=dp[i][j+1]) i++; else j++;
  }
  const ids = new Map<number,string>();
  let oldStart=0,newStart=0;
  for(const [oldEnd,newEnd] of [...matches,[old.length,incoming.length] as [number,number]]) {
    if(oldEnd-oldStart === newEnd-newStart)
      for(let k=0;k<oldEnd-oldStart;k++) ids.set(newStart+k,old[oldStart+k].id);
    if(oldEnd<old.length) ids.set(newEnd,old[oldEnd].id);
    oldStart=oldEnd+1;newStart=newEnd+1;
  }
  return incoming.map((line,index) => ({...line,id:ids.get(index) ?? prefix+newId()}));
}
