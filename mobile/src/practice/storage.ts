import type { StorageValues } from './model';
type Vault = { getItem(key: string): Promise<string | null>; setItem(key: string, value: string): Promise<void> };
const pending = new Map<string, Promise<unknown>>();
const unsaved = new Map<string, string>();

// 대기 중인 저장이 끝난 뒤 탈퇴 시에만 실패한 쓰기 폐기
export function forgetPracticeWrites(accountKey: string) {
  const prefix = accountKey + ':';
  for (const key of unsaved.keys()) if (key.startsWith(prefix)) unsaved.delete(key);
}

// 조회 중에도 백업이 발생할 수 있어 읽기·저장·계정 정리를 순차 처리
function queue<T>(key: string, work: () => Promise<T>) {
  const operation = (pending.get(key) ?? Promise.resolve()).catch(() => {}).then(work);
  pending.set(key, operation);
  function settled() {
    if (pending.get(key) === operation) pending.delete(key);
  }
  void operation.then(settled, settled);
  return operation;
}

// 계정 전환 전 저장 도중 추가된 요청까지 모든 학기의 쓰기 완료 대기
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
        try { parsed = JSON.parse(raw); } catch { /* 아래에서 원본 데이터 보존 */ }
        const usable = parsed && typeof parsed === 'object' && !Array.isArray(parsed);
        if (!usable || (valid && !valid(parsed))) {
          // 백업 실패 시 재시도를 위해 원본을 남기고 읽기 중단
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
          // 시험지를 다시 열거나 WebView를 재시작해도 저장을 재시도할 수 있도록 최신 답안 유지
          unsaved.set(key, raw);
          throw error;
        }
      });
    },
  };
}
