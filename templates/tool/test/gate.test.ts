import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { createGate } from '../platform/gate.mjs';

const ENV = { TOOL_PASSWORD: 'fixture-only-value-1234' };
const basic = (email: string, pw = ENV.TOOL_PASSWORD) => ({ authorization: `Basic ${Buffer.from(`${email}:${pw}`).toString('base64')}` });

async function setup(env: Record<string, string>, ready = true) {
  const seen: http.IncomingHttpHeaders[] = [];
  const app = http.createServer((req, res) => { seen.push(req.headers); res.end('ok'); }).listen(0);
  const gate = createGate({ env, failDelayMs: 0, upstream: { host: '127.0.0.1', port: (app.address() as { port: number }).port } });
  gate.setReady(ready);
  const server = http.createServer((q, s) => { gate.handler(q, s).catch(() => s.end()); }).listen(0);
  const base = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
  return { base, seen, close: () => { server.closeAllConnections(); server.close(); app.closeAllConnections(); app.close(); } };
}

test('비밀번호가 맞으면 통과하고, 앱에는 이메일만 전달된다', async () => {
  const t = await setup(ENV);
  try {
    assert.equal((await fetch(`${t.base}/x`, { headers: { ...basic('Kim@X.com'), 'x-ax-user': 'attacker@x.com' } })).status, 200);
    assert.equal(t.seen[0]!['x-ax-user'], 'kim@x.com');
    assert.equal(t.seen[0]!.authorization, undefined);
  } finally { t.close(); }
});

test('비밀번호 없음·틀림·이메일 아님은 401 이고 앱에 닿지 않는다', async () => {
  const t = await setup(ENV);
  try {
    for (const headers of [{}, basic('kim@x.com', 'wrong'), basic('kim'), { authorization: 'Basic !!' }] as Record<string, string>[]) {
      const r = await fetch(`${t.base}/`, { headers });
      assert.equal(r.status, 401);
      assert.match(r.headers.get('www-authenticate') ?? '', /^Basic /);
    }
    assert.equal(t.seen.length, 0);
  } finally { t.close(); }
});

test('허용 목록이 있으면 목록에 있는 이메일만 통과한다', async () => {
  const t = await setup({ ...ENV, TOOL_ALLOWED_EMAILS: 'kim@x.com, Lee@x.com' });
  try {
    assert.equal((await fetch(t.base, { headers: basic('lee@x.com') })).status, 200);
    assert.equal((await fetch(t.base, { headers: basic('other@x.com') })).status, 401);
  } finally { t.close(); }
});

test('비밀번호 설정이 없거나 짧으면 닫힌다(healthz 만 예외), 준비 전에는 503', async () => {
  for (const env of [{}, { TOOL_PASSWORD: 'short' }] as Record<string, string>[]) {
    const t = await setup(env);
    try {
      assert.equal((await fetch(t.base, { headers: basic('kim@x.com', env.TOOL_PASSWORD ?? '') })).status, 503);
      assert.equal((await fetch(`${t.base}/healthz`)).status, 200);
    } finally { t.close(); }
  }
  const s = await setup(ENV, false);
  try { assert.equal((await fetch(`${s.base}/healthz`)).status, 503); } finally { s.close(); }
});

test('다른 사이트에서 보낸 쓰기 요청은 403', async () => {
  const t = await setup(ENV);
  try {
    const post = (site: string) => fetch(t.base, { method: 'POST', body: '{}', headers: { ...basic('kim@x.com'), 'sec-fetch-site': site } });
    assert.equal((await post('cross-site')).status, 403);
    assert.equal((await post('same-origin')).status, 200);
  } finally { t.close(); }
});
