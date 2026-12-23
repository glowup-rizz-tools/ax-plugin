import test from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../src/app.ts';
import { loadConfig } from '../src/config.ts';

async function withServer(env: NodeJS.ProcessEnv, fn: (base: string) => Promise<void>) {
  const server = createApp(loadConfig(env)).listen(0);
  const address = server.address();
  assert.ok(address && typeof address === 'object');
  try { await fn(`http://127.0.0.1:${address.port}`); } finally { server.closeAllConnections(); server.close(); }
}

test('healthz returns ok', async () => {
  await withServer({}, async (base) => {
    const r = await fetch(`${base}/healthz`);
    assert.equal(r.status, 200);
    assert.equal(((await r.json()) as { ok: boolean }).ok, true);
  });
});

test('root shows tool id from config', async () => {
  await withServer({ TOOL_ID: 'demo' }, async (base) => {
    const r = await fetch(`${base}/`);
    assert.match(await r.text(), /demo/);
  });
});

test('sample goes through the service and repository layers', async () => {
  await withServer({}, async (base) => {
    const r = await fetch(`${base}/sample`);
    assert.deepEqual(await r.json(), { rows: [] });
  });
});

test('unknown path is 404', async () => {
  await withServer({}, async (base) => {
    assert.equal((await fetch(`${base}/nope`)).status, 404);
  });
});

test('add then list keeps the data (memory repository)', async () => {
  await withServer({}, async (base) => {
    const post = await fetch(`${base}/api/products`, { method: 'POST', body: JSON.stringify({ name: '샘플' }) });
    assert.equal(post.status, 201);
    const r = await fetch(`${base}/api/products`);
    assert.deepEqual(await r.json(), { rows: [await post.json()] });
  });
});

test('empty name is rejected', async () => {
  await withServer({}, async (base) => {
    const r = await fetch(`${base}/api/products`, { method: 'POST', body: JSON.stringify({ name: '  ' }) });
    assert.equal(r.status, 400);
  });
});
