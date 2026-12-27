export type TeamConnection = Readonly<{ origin: string; access: string }>;

export function parseTeamConnection(value: string): TeamConnection | null {
  const match = /^(https:\/\/[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com)#([0-9a-f]{32})$/.exec(value.trim());
  return match ? { origin: match[1], access: match[2] } : null;
}

type StoredTeam = TeamConnection & { readonly draftOrigin: string };

// 검증된 터널 주소 변경 시 토큰·학생 작업 이동 없이 이전 초안 경로 유지
export function readStoredTeam(value: string): StoredTeam | null {
  const legacy = parseTeamConnection(value);
  if (legacy) return { ...legacy, draftOrigin: legacy.origin };
  try {
    const record = JSON.parse(value);
    if (typeof record?.link !== 'string' || typeof record.draftOrigin !== 'string') return null;
    const team = parseTeamConnection(record.link);
    if (!team || parseTeamConnection(record.draftOrigin + '#' + team.access)?.origin !== record.draftOrigin) return null;
    return { ...team, draftOrigin: record.draftOrigin };
  } catch {
    return null;
  }
}

export function verifiedTeamRecord(candidate: TeamConnection, previous: StoredTeam | null, confirmedRotation = false): string {
  return JSON.stringify({
    link: candidate.origin + '#' + candidate.access,
    draftOrigin: previous && (previous.access === candidate.access || confirmedRotation)
      ? previous.draftOrigin : candidate.origin,
  });
}

// 연결 코드는 앱의 요청에만 포함하고 WebView 메시지와 URL에서 제외
export function teamTransport(team: TeamConnection | null, transport: typeof fetch = fetch): typeof fetch {
  return async (input, init) => {
    if (!team || typeof input !== 'string' || !input.startsWith(team.origin + '/') || new URL(input).origin !== team.origin) {
      throw new Error('팀 서버 주소를 확인해 주세요.');
    }
    const headers = new Headers(init?.headers);
    headers.set('X-Didgo-Team', team.access);
    const request = { ...init, headers, credentials: 'omit', redirect: 'error' } as const;
    const response = await transport(input, request);
    // 터널에서 530 응답을 받으면 취소되지 않은 GET 요청만 한 번 재시도
    if (response.status !== 530 || (init?.method ?? 'GET').toUpperCase() !== 'GET' || init?.signal?.aborted) return response;
    await new Promise(resolve => setTimeout(resolve, 800));
    if (init?.signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    return transport(input, request);
  };
}

export async function checkTeamServer(team: TeamConnection, transport: typeof fetch = fetch): Promise<boolean> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await teamTransport(team, transport)(team.origin + '/health', {
      method: 'GET', headers: { Accept: 'application/json' }, signal: controller.signal,
    });
    if (response.status !== 200 || response.redirected) return false;
    const result = await response.json();
    return result?.status === 'ok' && result?.database === 'postgresql';
  } catch {
    return false;
  } finally {
    clearTimeout(timeout);
  }
}
