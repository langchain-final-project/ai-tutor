import assert from 'node:assert/strict';
import test from 'node:test';
import { createAccountApi } from '../src/account/api.ts';
import { createApi } from '../src/api/client.ts';
import { clearAccountStorage, flushAccountWrites } from '../src/account/storage.ts';
import { createPracticeStorage } from '../src/practice/storage.ts';
import { storageKey } from '../src/practice/model.ts';
import { tutorWebRoute } from '../src/tutor-web/protocol.ts';
import { practiceHtml } from '../src/practice/html.ts';

const origin = 'https://a.example';
test('concept links preserve the selected lesson and open inside the APK', () => {
  const hash = '#practice/concepts/m1-s1/u03/m1.s1.u03.c008';
  const route = tutorWebRoute(hash + '/78?origin=today');
  assert.deepEqual(route, {kind:'concept', semester:'m1-s1', hash});
  assert.equal(tutorWebRoute(hash.replace('u03/', 'u01/')), null);
  assert.equal(tutorWebRoute(hash + '/bad'), null);
  assert.equal(tutorWebRoute(origin + '/' + hash), null);
  const html = practiceHtml('concepts', route.semester, {data: {}, images: {}}, {}, '', '', hash);
  assert.ok(html.includes('location.replace("' + hash + '")'));
});

test('failed writes stop a server switch but cannot resurrect a withdrawn account', async () => {
  const key = storageKey(origin,'alice') + ':m1-s1';
  const store = createPracticeStorage({async getItem(){return null}, async setItem(){throw Error('disk')}});
  await assert.rejects(store.write(key, {a:'x'}));
  await assert.rejects(flushAccountWrites('alice', origin, async () => {}));
  await assert.rejects(flushAccountWrites('bob', origin, async () => {throw Error('question')}));
  const owned = 'didgo.question.v1:' + origin + ':alice';
  const other = owned + '2';
  const values = new Set([owned, other, key + ':recovery']);
  let attempts = 0;
  await clearAccountStorage({
    async getAllKeys(){return [...values]},
    async multiRemove(keys){
      values.delete(keys[0]);
      if (++attempts === 1) throw Error('partial write');
      for (const item of keys) values.delete(item);
    },
  }, 'alice', [origin, origin], async () => {throw Error('disk')});
  assert.equal(attempts, 2);
  assert.deepEqual([...values],[other]);
  assert.equal(store.hasUnsaved(key),false);
  await assert.rejects(clearAccountStorage({
    async getAllKeys(){return [owned]}, async multiRemove(){},
  },'alice',[origin]));
});

test('a confirmed withdrawal still clears the UI and allows device cleanup if credentials fail to clear', async () => {
  let invalidated = false;
  const api = createApi(origin, {
    read:async () => JSON.stringify({token:'fake',expiresAt:Date.now()+60000}),
    clear:async () => {throw Error('locked')},
  }, async url => url.endsWith('/withdrawal') ? new Response(null,{status:204}) :
    Response.json({user_id:'alice',name:'tester',email:'test@example.test'}));
  api.onInvalidated(() => {invalidated=true});
  await api.restore();
  assert.equal(api.lastRecordsRead(),undefined);
  await api.get('/mobile/learning-records?limit=1');
  assert.ok(api.lastRecordsRead() > 0);
  assert.deepEqual(await createAccountApi(api).withdraw('password'),{sessionCleared:false});
  assert.equal(invalidated,true);
  assert.equal(api.lastRecordsRead(),undefined);
  await assert.rejects(createAccountApi({async post(){throw Error('denied')}}).withdraw('bad'));
});
