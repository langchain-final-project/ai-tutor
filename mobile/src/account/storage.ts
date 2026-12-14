import { storageKey } from '../practice/model.ts';
import { flushPracticeWrites, forgetPracticeWrites } from '../practice/storage.ts';
import { flushTutorWrites, forgetTutorWrites, tutorIndexKey } from '../tutor-web/storage.ts';

export function accountStorageKeys(keys: readonly string[], origin: string, user: string) {
    const draft = `didgo.question.v1:${origin}:${user}`;
    const exams = `didgo.practice.v1:${encodeURIComponent(origin)}:${encodeURIComponent(user)}`;
    const tutor = tutorIndexKey(`${origin}:${user}`);
    return keys.filter(key => [draft, exams, tutor].some(prefix => key === prefix || key.startsWith(prefix + ':')));
}

type DeviceStorage = {
    getAllKeys(): Promise<readonly string[]>;
    multiRemove(keys: string[]): Promise<void>;
};

// Server switches must stop on failed writes. Withdrawal must still remove
// everything for this account after outstanding writes have settled.
export async function flushAccountWrites(user: string, origin: string, flushQuestion: () => Promise<void>) {
    const results = await Promise.allSettled([
        flushQuestion(), flushTutorWrites(origin + ':' + user, true), flushPracticeWrites(storageKey(origin, user)),
    ]);
    if (results.some(result => result.status === 'rejected')) {
        throw new Error('아직 저장하지 못한 풀이가 있어요. 해당 화면에서 다시 저장한 뒤 서버를 변경해 주세요.');
    }
}

export async function clearAccountStorage(storage: DeviceStorage, user: string, origins: readonly string[],
    flushQuestion: () => Promise<void> = async () => {}) {
    if (!user || !origins.length) throw new Error('계정 정보를 확인해 주세요.');
    const scopes = [...new Set(origins)];
    await Promise.allSettled([flushQuestion(), ...scopes.flatMap(origin => [
        flushTutorWrites(origin + ':' + user), flushPracticeWrites(storageKey(origin, user)),
    ])]);
    for (const origin of scopes) {
        forgetPracticeWrites(storageKey(origin, user));
        forgetTutorWrites(origin + ':' + user);
    }
    // AsyncStorage can partially complete a multiRemove. Re-read the owned
    // keys only, retry once and never report success for a partial removal.
    const ownedKeys = async () => {
        const keys = await storage.getAllKeys();
        return scopes.flatMap(origin => accountStorageKeys(keys, origin, user));
    };
    for (let pass = 0; pass < 2; pass++) {
        try {
            const keys = await ownedKeys();
            if (!keys.length) return;
            await storage.multiRemove(keys);
        } catch (error) {
            if (pass) throw error;
        }
    }
    if ((await ownedKeys()).length) throw new Error('기기 기록 일부를 지우지 못했어요.');
}
