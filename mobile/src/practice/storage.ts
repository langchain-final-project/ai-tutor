import type { StorageValues } from './model';
type Vault = { getItem(key: string): Promise<string | null>; setItem(key: string, value: string): Promise<void> };
export function createPracticeStorage(vault: Vault) {
  const pending = new Map<string, Promise<void>>();
  return {
    async read(key: string): Promise<unknown> {
      await pending.get(key)?.catch(() => {});
      const raw = await vault.getItem(key);
      if (!raw) return {};
      try { return JSON.parse(raw); } catch { return {}; }
    },
    write(key: string, values: StorageValues) {
      const raw = JSON.stringify(values);
      const operation = (pending.get(key) ?? Promise.resolve()).catch(() => {}).then(() => vault.setItem(key, raw));
      pending.set(key, operation);
      void operation.finally(() => { if (pending.get(key) === operation) pending.delete(key); }).catch(() => {});
      return operation;
    },
  };
}
