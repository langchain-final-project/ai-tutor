export function accountStorageKeys(keys: readonly string[], origin: string, user: string) {
    const draft = `didgo.question.v1:${origin}:${user}`;
    const exams = `didgo.practice.v1:${encodeURIComponent(origin)}:${encodeURIComponent(user)}`;
    return keys.filter(key => key === draft || key.startsWith(draft + ':') || key === exams || key.startsWith(exams + ':'));
}
