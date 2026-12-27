import assert from 'node:assert/strict';
import test from 'node:test';
import { checkTeamServer, parseTeamConnection, readStoredTeam, teamTransport, verifiedTeamRecord } from '../src/api/teamConnection.ts';
import { createApi } from '../src/api/client.ts';

const origin = 'https://sample-gateway.trycloudflare.com';
const access = 'a0'.repeat(16);
const link = origin + '#' + access;
const team = { origin, access };

test('legacy drafts survive multiple same-team rotations without changing the request origin', () => {
  const old = readStoredTeam(link);
  assert.equal(old.draftOrigin, origin);
  const rotated = { origin: 'https://next.trycloudflare.com', access };
  const next = readStoredTeam(verifiedTeamRecord(rotated, old));
  assert.equal(next.origin, rotated.origin);
  assert.equal(next.draftOrigin, origin);
  const last = { origin: 'https://last.trycloudflare.com', access };
  assert.equal(readStoredTeam(verifiedTeamRecord(last, next)).draftOrigin, origin);
  assert.equal(readStoredTeam(verifiedTeamRecord({ ...last, access: 'b'.repeat(32) }, next)).draftOrigin, last.origin);
  const confirmed = readStoredTeam(verifiedTeamRecord({ ...last, access: 'b'.repeat(32) }, next, true));
  assert.equal(confirmed.draftOrigin, origin);
  assert.equal(confirmed.origin, last.origin);
  assert.equal(confirmed.access, 'b'.repeat(32));
  for (const raw of ['', '{}', 'null', JSON.stringify({ link, draftOrigin: 'https://wrong.test' })]) {
    assert.equal(readStoredTeam(raw), null);
  }
});

test('530 recovers reads once but never repeats a submission or clears the session', async () => {
  const calls = [];
  const send = teamTransport(team, async (path, init) => {
    calls.push([path, init.method || 'GET']);
    if (calls.length === 2) return Response.json({ saved: true });
    return new Response('tunnel', { status: 530 });
  });
  const api = createApi(origin, { read: async () => null, clear: async () => assert.fail('session cleared') }, send);
  assert.deepEqual(await api.get('/saved'), { saved: true });
  await assert.rejects(api.post('/submit', {}), /서버 연결/);
  assert.equal((await api.webResponse('/upload', { method: 'POST' })).status, 530);
  assert.equal((await api.webResponse('/saved')).status, 530);
  assert.deepEqual(calls.map(([, method]) => method), ['GET', 'GET', 'POST', 'POST', 'GET', 'GET']);
});

test('an aborted refresh does not retry the tunnel request', async () => {
  const controller = new AbortController();
  let count = 0;
  const send = teamTransport(team, async () => {
    count++;
    setTimeout(() => controller.abort(), 5);
    return new Response('', { status: 530 });
  });
  await assert.rejects(send(origin + '/me', { signal: controller.signal }), { name: 'AbortError' });
  assert.equal(count, 1);
});

test('team connection only accepts an HTTPS tunnel with a single lowercase hex code', () => {
  assert.deepEqual(parseTeamConnection('  ' + link + '\n'), team);
  for (const malformed of [origin, link.slice(0, -1), link + '1', link + '#', origin + '#' + access.toUpperCase(),
    ...['http://sample.trycloudflare.com', origin + '/', origin + '/health', origin + '?x=1',
      origin + '.example.test', origin + ':443', 'https://user@sample.trycloudflare.com', 'https://sample.sub.trycloudflare.com',
      'https://-test.trycloudflare.com', 'https://sample-.trycloudflare.com', 'https://sample\\.trycloudflare.com',
    ].map(url => url + '#' + access)]) {
    assert.equal(parseTeamConnection(malformed), null);
  }
});

test('health check sends no user session and accepts only a healthy PostgreSQL deployment', async () => {
  assert.equal(await checkTeamServer(team, async (url, options) => {
    assert.equal(url, origin + '/health');
    assert.equal(options.method, 'GET');
    assert.equal(options.headers.get('X-Didgo-Team'), access);
    assert.equal(options.headers.has('cookie'), false);
    assert.equal(options.credentials, 'omit');
    assert.equal(options.redirect, 'error');
    return Response.json({ status: 'ok', database: 'postgresql' });
  }), true);
  for (const bad of [
    async () => Response.json({ status: 'ok', database: 'sqlite' }),
    async () => Response.json({ status: 'failed', database: 'postgresql' }),
    async () => Response.json({ status: 'ok', database: 'postgresql' }, { status: 403 }),
    async () => new Response('<html>'),
    async () => { throw new Error('network'); },
  ]) assert.equal(await checkTeamServer(team, bad), false);
});

test('missing server and requests to other origins cannot forward any credentials', async () => {
  let count = 0;
  const send = async () => { count++; return new Response(); };
  await assert.rejects(teamTransport(null, send)(origin + '/me'));
  for (const path of [origin + '.example.test/me', origin + '@example.test/me', 'https://other.trycloudflare.com/me']) {
    await assert.rejects(teamTransport(team, send)(path, { headers: { Cookie: 'example' } }));
  }
  assert.equal(count, 0);
});

test('native login and WebView uploads preserve cookies and multipart boundary generation', async () => {
  const calls = [];
  const transport = teamTransport(team, async (url, init) => {
    calls.push({ url, ...init });
    if (url.endsWith('/auth/login')) return Response.json({}, { headers: { 'Set-Cookie': 'didgo_session=test; Max-Age=3600' } });
    return Response.json({ user_id: 'test' });
  });
  const api = createApi(origin, { read: async () => null, save: async () => {}, clear: async () => {} }, transport);
  await api.login('test@example.test', 'fixture', false);
  const body = new FormData();
  body.append('test', 'value');
  await api.webResponse('/ocr-jobs', { method: 'POST', body, headers: { 'X-Didgo-Team': 'spoofed' } });
  assert.equal(calls.length, 3);
  for (const call of calls) {
    assert.equal(call.headers.get('X-Didgo-Team'), access);
    assert.equal(call.credentials, 'omit');
    assert.equal(call.redirect, 'error');
    assert.ok(!call.url.includes(access));
  }
  assert.equal(calls[0].headers.get('Content-Type'), 'application/json');
  assert.equal(calls[0].headers.has('Cookie'), false);
  assert.equal(calls[1].headers.get('Cookie'), 'didgo_session=test');
  assert.equal(calls[2].headers.get('Cookie'), 'didgo_session=test');
  assert.equal(calls[2].headers.has('Content-Type'), false);
  assert.equal(calls[2].body, body);
});
