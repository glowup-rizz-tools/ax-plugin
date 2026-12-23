// 서버 시험: 실제로 띄워 놓고 요청을 보낸다(이 파일은 어느 도구에나 필요하므로 지우지 않는다).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import express, { type Request } from 'express';
import { createApp } from '../server/app.ts';
import { loadConfig } from '../server/config.ts';
import { errorHandler } from '../server/http/errors.ts';
import { createUserReader } from '../server/http/user.ts';

const webDir = fs.mkdtempSync(path.join(os.tmpdir(), 'web-'));
fs.mkdirSync(path.join(webDir, 'assets'));
fs.writeFileSync(path.join(webDir, 'index.html'), '<title>첫 화면</title>');
fs.writeFileSync(path.join(webDir, 'assets', 'a.js'), '1');
test.after(() => fs.rmSync(webDir, { recursive: true }));

async function serve(app: express.Express, fn: (base: string) => Promise<void>) {
  const server = app.listen(0);
  await new Promise((r) => server.once('listening', r));
  try { await fn(`http://127.0.0.1:${(server.address() as { port: number }).port}`); } finally { server.closeAllConnections(); server.close(); }
}
const app = () => createApp({ ...loadConfig({ TOOL_ID: 'demo' }), webDir });

test('상태 확인, 없는 API, 화면 주소에 맞게 답한다', async () => {
  await serve(app(), async (base) => {
    assert.deepEqual(await (await fetch(`${base}/healthz`)).json(), { ok: true, tool: 'demo', version: 'dev' });
    const none = await fetch(`${base}/api/nope`);
    assert.equal(none.status, 404);
    assert.match(none.headers.get('content-type') ?? '', /json/);
    for (const p of ['/', '/memos/3']) assert.match(await (await fetch(base + p)).text(), /첫 화면/);
    assert.match((await fetch(`${base}/assets/a.js`)).headers.get('cache-control') ?? '', /immutable/);
    assert.equal((await fetch(`${base}/assets/old.js`)).status, 404); // 없는 파일을 첫 화면으로 대신하지 않는다
  });
});

test('서버 오류는 500 이고, 오류 문구를 화면에도 기록에도 남기지 않는다', async (t) => {
  const log = t.mock.method(console, 'error', () => {});
  const broken = express();
  broken.get('/', async () => { throw new Error('비밀 주소 db.example'); });
  broken.use(errorHandler);
  await serve(broken, async (base) => {
    const r = await fetch(base);
    assert.equal(r.status, 500);
    assert.doesNotMatch(await r.text(), /비밀 주소/);
  });
  assert.equal(log.mock.callCount(), 1);
  assert.doesNotMatch(JSON.stringify(log.mock.calls[0]!.arguments), /비밀 주소/);
});

test('배포 환경에서 DB 주소가 없으면 시작하지 않는다', () => {
  assert.throws(() => createApp(loadConfig({ NODE_ENV: 'production' })), /DATABASE_URL/);
});

test('배포 환경에서는 로그인을 거치지 않은 요청의 사용자를 지어내지 않는다', () => {
  const req = (user?: string) => ({ get: () => user }) as unknown as Request;
  assert.equal(createUserReader(true)(req('kim@x.com')), 'kim@x.com');
  assert.throws(() => createUserReader(true)(req()), /로그인/);
  assert.equal(createUserReader(false)(req()), 'local@localhost');
});
