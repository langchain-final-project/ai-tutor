import type { StorageValues } from './model';
type Vault = { getItem(key: string): Promise<string | null>; setItem(key: string, value: string): Promise<void> };
const pending = new Map<string, Promise<unknown>>();
const unsaved = new Map<string, string>();

// Only withdrawal discards failed writes, once flushPracticeWrites has settled.
export function forgetPracticeWrites(accountKey: string) {
  const prefix = accountKey + ':';
  for (const key of unsaved.keys()) if (key.startsWith(prefix)) unsaved.delete(key);
}

// Reads include a possible backup. Serialize them with saves and account cleanup.
function queue<T>(key: string, work: () => Promise<T>) {
  const operation = (pending.get(key) ?? Promise.resolve()).catch(() => {}).then(work);
  pending.set(key, operation);
  function settled() {
    if (pending.get(key) === operation) pending.delete(key);
  }
  void operation.then(settled, settled);
  return operation;
}

// Account transitions must wait for every semester, including a newer write
// queued while the previous one is still being persisted.
export async function flushPracticeWrites(accountKey: string) {
  const prefix = accountKey + ':';
  for (;;) {
    const writes = [...pending].filter(([key]) => key.startsWith(prefix));
    if (!writes.length) break;
    await Promise.allSettled(writes.map(([, operation]) => operation));
  }
  if ([...unsaved.keys()].some(key => key.startsWith(prefix))) throw new Error('시험 답안을 저장하지 못했어요. 시험 화면에서 다시 저장해 주세요.');
}

export function createPracticeStorage(vault: Vault) {
  return {
    hasUnsaved: (key: string) => unsaved.has(key),
    read(key: string, valid?: (value: unknown) => boolean) {
      return queue(key, async () => {
        const raw = unsaved.get(key) ?? await vault.getItem(key);
        if (raw === null) return {};
        let parsed: unknown;
        try { parsed = JSON.parse(raw); } catch { /* Preserve the original bytes below. */ }
        const usable = parsed && typeof parsed === 'object' && !Array.isArray(parsed);
        if (!usable || (valid && !valid(parsed))) {
          // A failed backup rejects the read and leaves the original intact for a retry.
          const backup = key + ':recovery';
          if (await vault.getItem(backup) !== raw) await vault.setItem(backup, raw);
        }
        return usable ? parsed : {};
      });
    },
    write(key: string, values: StorageValues) {
      const raw = JSON.stringify(values);
      return queue(key, async () => {
        try {
          await vault.setItem(key, raw);
          unsaved.delete(key);
        } catch (error) {
          // Returning to the paper or restarting its WebView must not revert to
          // an older sheet before the user gets a chance to retry the save.
          unsaved.set(key, raw);
          throw error;
        }
      });
    },
  };
}
