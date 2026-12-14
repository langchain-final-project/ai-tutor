type Storage = {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
  removeItem(key: string): Promise<void>;
};
export type TutorValues = Record<string, string>;
type Part = { token: string; count: number };
type Index = Record<string, Part>;
const chunkSize = 200000;
const maxValue = 50 * 1024 * 1024;
export const tutorIndexKey = (scope: string) => `didgo.web-tutor.v1:${scope}:index`;

// A tab can be remounted while writes from its previous WebView are in flight.
// Serialize the read-modify-write of the shared index across those instances.
const tails = new Map<string, Promise<void>>();
const failures = new Map<string, Set<string>>();
export function forgetTutorWrites(scope: string) { failures.delete(scope); }
export async function flushTutorWrites(scope: string, strict = false) {
  while (tails.has(scope)) await tails.get(scope)?.catch(() => {});
  if (strict && failures.get(scope)?.size) throw new Error('아직 기기에 저장하지 못한 풀이가 있어요.');
}

function isPart(value: unknown): value is Part {
  const item = value as Part | null;
  return !!item && typeof item.token === 'string' && /^[a-z0-9]+-[a-z0-9]+$/.test(item.token) &&
    Number.isInteger(item.count) && item.count > 0 && item.count <= Math.ceil(maxValue / chunkSize);
}

export function createTutorStorage(storage: Storage, scope: string, onDamage?: () => void) {
  const indexKey = tutorIndexKey(scope);
  const chunkKey = (token: string, i: number) => `${indexKey}:${token}:${i}`;

  async function index(writing = false): Promise<Index> {
    const raw = await storage.getItem(indexKey);
    if (raw === null) return {};
    try {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) return parsed;
    } catch { /* Preserve the original index in this account's namespace. */ }
    onDamage?.();
    if (writing) await storage.setItem(indexKey + ':damaged', raw);
    return {};
  }

  return {
    async read(): Promise<TutorValues> {
      await flushTutorWrites(scope);
      const values: TutorValues = {};
      for (const [key, item] of Object.entries(await index())) {
        if (!isPart(item) || key === '__proto__') {
          onDamage?.();
          continue;
        }
        let value = '';
        for (let i = 0; i < item.count; i++) {
          const chunk = await storage.getItem(chunkKey(item.token, i));
          if (chunk === null || chunk.length > chunkSize || value.length + chunk.length > maxValue) {
            onDamage?.();
            break;
          }
          value += chunk;
          if (i === item.count - 1) values[key] = value;
        }
      }
      return values;
    },
    write(key: string, value: string | null) {
      const task = (tails.get(scope) ?? Promise.resolve()).catch(() => {}).then(async () => {
        if (key === '__proto__' || (value && value.length > maxValue)) throw new Error('Invalid draft');
        const next = await index(true);
        const previous = next[key];
        if (value === null) delete next[key];
        else {
          const token = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
          const count = Math.max(1, Math.ceil(value.length / chunkSize));
          for (let i = 0; i < count; i++) {
            await storage.setItem(chunkKey(token, i), value.slice(i * chunkSize, (i + 1) * chunkSize));
          }
          next[key] = { token, count };
        }
        // Keep the previous entry until every new chunk and its index are durable.
        await storage.setItem(indexKey, JSON.stringify(next));
        if (isPart(previous)) {
          for (let i = 0; i < previous.count; i++) {
            await storage.removeItem(chunkKey(previous.token, i)).catch(() => {});
          }
        }
      });
      tails.set(scope, task);
      const done = () => { if (tails.get(scope) === task) tails.delete(scope); };
      task.then(() => {
        const failed = failures.get(scope);
        failed?.delete(key);
        if (!failed?.size) failures.delete(scope);
        done();
      }, () => {
        const failed = failures.get(scope) ?? new Set<string>();
        failed.add(key);
        failures.set(scope, failed);
        done();
      });
      return task;
    },
    flush: () => flushTutorWrites(scope, true),
  };
}
