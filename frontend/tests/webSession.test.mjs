import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

const source = readFileSync(new URL('../src/web-session.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const load = new Function('exports', 'window', 'document', 'localStorage', 'fetch', outputText);
const tick = () => new Promise(setImmediate);

function tab(fetch, localStorage = {}) {
  const window = new EventTarget();
  const document = new EventTarget();
  const session = {};
  load(session, window, document, localStorage, fetch);
  return { window, document, ...session };
}

test('only a successful change notifies other tabs and closes them before cleanup', async () => {
  const signals = [];
  const owner = tab(() => assert.fail('closed page attempted a request'));
  let closed = 0;
  const stop = owner.watchWebSession('student-A', () => {
    assert.equal(owner.isSessionClosed(), true);
    closed++;
  });
  const login = tab(async (_url, { body }) => body ? Response.json({ user_id: 'student-B' }) :
    new Response(null, { status: 401 }), {
    setItem(key, newValue) {
      signals.push([key, newValue]);
      owner.window.dispatchEvent(Object.assign(new Event('storage'), { key, newValue }));
    },
  });
  owner.window.dispatchEvent(Object.assign(new Event('storage'), { key: 'unrelated' }));
  await login.send('/auth/login', { method: 'POST' });
  assert.equal(closed, 0);
  await login.send('/auth/login', { method: 'POST', body: 'private' });
  assert.equal(closed, 1);
  assert.equal(signals.length, 1);
  assert.equal(signals[0][0], 'didgo:session-change');
  assert.match(signals[0][1], /^\d+$/);
  stop();
  await assert.rejects(owner.send('/me/preferences', { method: 'PATCH' }), { name: 'AbortError' });
});

test('a save racing a cookie change preserves request options and closes once on mismatch', async () => {
  const calls = [];
  const page = tab(async (url, options) => {
    calls.push({ url, ...options });
    return new Response(null, { status: 401 });
  });
  let closed = 0;
  page.watchWebSession('student-A', () => closed++);
  const signal = new AbortController().signal;
  await page.send('/me/preferences', {
    method: 'PATCH', signal, headers: { 'Content-Type': 'application/json' }, body: '{}',
  });
  assert.equal(closed, 1);
  await assert.rejects(page.send('/auth/logout', { method: 'POST' }), { name: 'AbortError' });
  assert.equal(calls.length, 1);
  const [call] = calls;
  assert.equal(call.url, '/api/me/preferences');
  assert.equal(call.signal, signal);
  assert.equal(call.credentials, 'same-origin');
  assert.equal(call.headers.get('content-type'), 'application/json');
  assert.equal(call.headers.get('X-Didgo-Expected-User'), 'student-A');
  assert.equal(call.body, '{}');
});

test('focus checks preserve work on temporary errors, then detect a changed owner after restoration', async () => {
  let checks = 0;
  const page = tab(async (url, { cache }) => {
    assert.equal(url, '/api/me');
    assert.equal(cache, 'no-store');
    checks++;
    if (checks === 1) throw new TypeError('offline');
    if (checks === 2) return new Response(null, { status: 503 });
    return Response.json({ user_id: checks === 3 ? 'student-A' : 'student-B' });
  });
  let closed = 0;
  page.watchWebSession('student-A', () => closed++);
  for (let i = 0; i < 3; i++) {
    page.window.dispatchEvent(new Event('focus'));
    page.document.dispatchEvent(new Event('visibilitychange'));
    await tick();
  }
  assert.equal(checks, 3);
  assert.equal(closed, 0);
  page.window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }));
  await tick();
  assert.equal(closed, 1);
});

test('late responses cannot repopulate a signed-out page even if storage is disabled', async () => {
  const pending = Promise.withResolvers();
  const page = tab(url => url === '/api/auth/logout' ? new Response(null, { status: 204 }) : pending.promise,
    { setItem() { throw new Error('disabled'); } });
  page.watchWebSession('student-A', () => assert.fail('the initiating page handles its own redirect'));
  const records = page.send('/mobile/learning-records', {});
  await page.send('/auth/logout', { method: 'POST' });
  assert.equal(page.isSessionClosed(), true);
  pending.resolve(Response.json({ sessions: [] }));
  await assert.rejects(records, { name: 'AbortError' });
});

test('requests without a web page keep their original headers and credentials', async () => {
  const page = tab((_url, { headers, credentials }) => {
    assert.equal(headers['X-Didgo-Expected-User'], undefined);
    assert.equal(credentials, 'same-origin');
    return new Response(null, { status: 204 });
  });
  await page.send('/admin/session', { headers: {} });
});
