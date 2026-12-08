import test from 'node:test';
import assert from 'node:assert/strict';
import { createApi, ApiError, ConnectionError, readSessionCookie } from '../src/api/client.ts';

const profile = { user_id: 'qa-user', name: '학생', email: 'student@example.test' };
const token = 'test-session-token';
function fixture(handler, initial = null) {
  let saved = initial; const calls = [];
  const vault = { read: async () => saved, save: async (value) => { saved = value; }, clear: async () => { saved = null; } };
  const transport = async (url, init) => { calls.push({ url, init }); return handler(url, init); };
  return { api: createApi('https://api.example.test', vault, transport), calls, saved: () => saved };
}
const json = (value, status = 200, headers = {}) => new Response(JSON.stringify(value), { status, headers });
test('login uses the issued session for /me and persists only when requested', async () => {
  const f = fixture((url) => url.endsWith('/auth/login') ? json({ user_id: profile.user_id }, 200, { 'set-cookie': `didgo_session=${token}; HttpOnly; Max-Age=120; Path=/` }) : json(profile));
  assert.deepEqual(await f.api.login(' STUDENT@EXAMPLE.TEST ', 'private-password', true), profile);
  assert.equal(f.calls[1].init.headers.Cookie, `didgo_session=${token}`);
  assert.deepEqual(JSON.parse(f.calls[0].init.body), { email: 'student@example.test', password: 'private-password', remember_me: true });
  assert.equal(JSON.parse(f.saved()).token, token);
  assert.ok(!f.saved().includes('private-password'));
});
test('unchecked remember never persists a session', async () => {
  const f = fixture((url) => url.endsWith('/auth/login') ? json({}, 200, { 'set-cookie': `didgo_session=${token}; HttpOnly; Path=/` }) : json(profile));
  await f.api.login(profile.email, 'private-password', false);
  assert.equal(f.saved(), null);
});
test('bad credentials cannot leave a previous account session behind', async () => {
  const f = fixture(() => json({ detail: 'Invalid email or password' }, 401), JSON.stringify({ token, expiresAt: Date.now() + 100000 }));
  await assert.rejects(f.api.login(profile.email, 'wrong-password', true), (error) => error instanceof ApiError && error.status === 401);
  assert.equal(f.saved(), null);
});
test('expired stored sessions are removed without sending them', async () => {
  const f = fixture(() => assert.fail('no request expected'), JSON.stringify({ token, expiresAt: Date.now() - 1 }));
  assert.equal(await f.api.restore(), null); assert.equal(f.calls.length, 0); assert.equal(f.saved(), null);
});
test('401 clears and invalidates; network failures keep a remembered session for retry', async () => {
  const stored = JSON.stringify({ token, expiresAt: Date.now() + 100000 });
  const offline = fixture(() => { throw new Error('offline'); }, stored);
  await assert.rejects(offline.api.restore(), ConnectionError); assert.equal(offline.saved(), stored);
  const expired = fixture(() => json({ detail: 'Authentication required' }, 401), stored);
  let invalidations = 0; expired.api.onInvalidated(() => invalidations++);
  assert.equal(await expired.api.restore(), null); assert.equal(expired.saved(), null); assert.equal(invalidations, 1);
});
test('logout revokes server session before clearing local credentials', async () => {
  const stored = JSON.stringify({ token, expiresAt: Date.now() + 100000 });
  const f = fixture((url) => url.endsWith('/auth/logout') ? new Response(null, { status: 204 }) : json(profile), stored);
  await f.api.restore(); await f.api.logout();
  assert.equal(f.calls[1].init.headers.Cookie, `didgo_session=${token}`); assert.equal(f.saved(), null);
  await f.api.get('/me'); assert.equal(f.calls[2].init.headers.Cookie, undefined);
});
test('foreign paths and malformed cookie tokens cannot be used', async () => {
  const f = fixture(() => assert.fail('no request expected'));
  await assert.rejects(f.api.get('//other.example/steal'));
  assert.equal(readSessionCookie('other_session=secret; Max-Age=100'), null);
  assert.equal(readSessionCookie('didgo_session=bad token; Path=/'), null);
});


test('signup normalizes identity fields but preserves passwords and does not create a login session', async () => {
  const f = fixture(() => json({ user_id: profile.user_id }, 201));
  const result = await f.api.signUp({ name: ' 학생 ', email: ' STUDENT@EXAMPLE.TEST ', password: ' spaced-password ', password_confirmation: ' spaced-password ' });
  assert.deepEqual(result, { user_id: profile.user_id });
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0].url, 'https://api.example.test/auth/signup');
  assert.equal(f.calls[0].init.headers.Cookie, undefined);
  assert.deepEqual(JSON.parse(f.calls[0].init.body), { name: '학생', email: 'student@example.test', password: ' spaced-password ', password_confirmation: ' spaced-password ' });
  assert.equal(f.saved(), null);
});

test('duplicate signup preserves server error and never persists credentials', async () => {
  const f = fixture(() => json({ detail: 'Email already registered' }, 409));
  await assert.rejects(f.api.signUp({ name: '학생', email: profile.email, password: 'private-password', password_confirmation: 'private-password' }), (error) => error instanceof ApiError && error.status === 409);
  assert.equal(f.saved(), null);
});

test('signup cannot claim completion when the server returns an invalid success response', async () => {
  const f = fixture(() => json({}, 201));
  await assert.rejects(f.api.signUp({ name: '학생', email: profile.email, password: 'private-password', password_confirmation: 'private-password' }), ConnectionError);
  assert.equal(f.saved(), null);
});
