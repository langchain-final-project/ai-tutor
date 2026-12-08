import { parseDraft, type QuestionDraft } from './state.ts';
type Storage = { getItem(key: string): Promise<string | null>; multiSet(pairs: [string, string][]): Promise<void> };
const sessionKey = (namespace: string, id: number) => `${namespace}:session:${id}`;
export async function saveQuestionDraft(storage: Storage, namespace: string, draft: QuestionDraft) {
  const raw = JSON.stringify(draft);
  await storage.multiSet([[namespace, raw], ...(draft.sessionId ? [[sessionKey(namespace, draft.sessionId), raw] as [string, string]] : [])]);
}
export async function readSessionDraft(storage: Storage, namespace: string, id: number) {
  const raw = await storage.getItem(sessionKey(namespace, id));
  if (!raw) return null;
  const value = parseDraft(raw);
  return value.sessionId === id ? value : null;
}
