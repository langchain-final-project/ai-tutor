export type TeamConnection = Readonly<{ origin: string; access: string }>;

export function parseTeamConnection(value: string): TeamConnection | null {
  const match = /^(https:\/\/[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com)#([0-9a-f]{32})$/.exec(value.trim());
  return match ? { origin: match[1], access: match[2] } : null;
}

type StoredTeam = TeamConnection & { readonly draftOrigin: string };

// v1.0.0–1 stored just the link. Keep the original draft namespace across
// verified tunnel rotations without moving tokens or copying student work.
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

// Keep the connection code in native requests, outside WebView messages and URLs.
export function teamTransport(team: TeamConnection | null, transport: typeof fetch = fetch): typeof fetch {
  return async (input, init) => {
    if (!team || typeof input !== 'string' || !input.startsWith(team.origin + '/') || new URL(input).origin !== team.origin) {
      throw new Error('팀 서버 주소를 확인해 주세요.');
    }
    const headers = new Headers(init?.headers);
    headers.set('X-Didgo-Team', team.access);
    const request = { ...init, headers, credentials: 'omit', redirect: 'error' } as const;
    const response = await transport(input, request);
    // A sleeping tunnel can briefly return a Cloudflare HTML error. Never
    // replay a submission, upload, login or any other write.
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
