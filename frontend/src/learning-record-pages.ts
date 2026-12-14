// Shared by browser and native clients. Data stays local to this request,
// so a later refresh or account switch never reuses a stale page.
export type RecordView = 'home' | 'summary' | 'full';
type Row = { id: number };
type Records<S, P> = { sessions: S[]; paths: P[] };
type Page<S, P> = Records<S, P> & { next_session_id: number | null; next_path_id: number | null };

function add<T extends Row>(map: Map<number,T>, rows: T[]) {
  if (!Array.isArray(rows)) throw new Error('학습 기록을 읽지 못했어요.');
  for (const row of rows) {
    if (!Number.isSafeInteger(row?.id) || row.id < 1) throw new Error('학습 기록 번호를 확인해 주세요.');
    map.set(row.id, row);
  }
}

function advance(next: number | null, previous: number | null) {
  if (next === null) return 0;
  if (!Number.isSafeInteger(next) || next < 1 || (previous !== null && next >= previous)) {
    const error = new Error('기록 목록을 다시 불러와 주세요.');
    error.name = 'Invalid record cursor';
    throw error;
  }
  return next;
}

export async function readRecordPages<S extends Row, P extends Row>(
  get: <T>(path:string) => Promise<T>,
  { view, signal, onProgress }: {
    view: RecordView; signal?: AbortSignal; onProgress?: (sessions:number) => void;
  },
): Promise<Records<S, P> & {limited:boolean}> {
  const sessions = new Map<number,S>(), paths = new Map<number,P>();
  let session: number | null = null, path: number | null = null;
  const check = () => { if (signal?.aborted) throw new DOMException('요청이 취소되었어요.', 'AbortError'); };
  do {
    check();
    const cursor = session === null ? '' : '&before_session_id=' + session + '&before_path_id=' + path;
    let page: Page<S,P>;
    try {
      page = await get<Page<S,P>>('/mobile/learning-records?limit=' + (view === 'home' ? 40 : 12) + '&view=' + view + cursor);
    } catch (error) {
      check();
      // Older servers only have the two list routes. Never fall back mid-page.
      if (session !== null || !error || typeof error !== 'object' || !('status' in error) || error.status !== 404) throw error;
      const [recent, learning] = await Promise.all([
        get<S[] | {sessions:S[]}>('/tutor-sessions?limit=100'), get<P[]>('/learning-paths?limit=100'),
      ]);
      check();
      const records = Array.isArray(recent) ? recent : recent?.sessions;
      if (!Array.isArray(records) || !Array.isArray(learning)) throw new Error('학습 기록을 읽지 못했어요.');
      return {sessions: records, paths: learning, limited: true};
    }
    check();
    add(sessions,page.sessions);
    add(paths,page.paths);
    session = advance(page.next_session_id, session);
    path = advance(page.next_path_id, path);
    if (session || path) onProgress?.(sessions.size);
  } while (session || path);
  return {sessions: [...sessions.values()], paths: [...paths.values()], limited: false};
}
