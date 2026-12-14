// Keep old, unowned answers intact; never assign them to a signed-in account implicitly.
export function webExamStorageId(id:string,userId?:string) {
  return userId ? `account:${encodeURIComponent(userId)}:${id}` : id;
}

// The offline APK supplies the same storage interface through its WebView.
// Commit answers first so a failed write never marks an older sheet as graded.
export function saveExamAnswers(store: Pick<Storage, 'setItem' | 'getItem'>, storageId: string, answers: Record<string, string>, graded: boolean) {
  const key = 'didgo-exam-v1-' + storageId;
  const raw = store.getItem(key);
  let sheet = answers;
  if (raw !== null) {
    let previous: unknown;
    try { previous = JSON.parse(raw); } catch { /* Preserve malformed attempts before replacing. */ }
    if (!previous || typeof previous !== 'object' || Array.isArray(previous) ||
        Object.values(previous).some(value => typeof value !== 'string')) {
      store.setItem(key + ':recovery', raw);
    } else {
      // A temporarily failed read can leave the paper with only the latest
      // edit. Merge missing answers, but keep explicit clears.
      sheet = { ...previous, ...answers };
    }
  }
  store.setItem(key, JSON.stringify(sheet));
  if (graded) store.setItem('didgo-exam-graded-v1-' + storageId, 'true');
  return sheet;
}
