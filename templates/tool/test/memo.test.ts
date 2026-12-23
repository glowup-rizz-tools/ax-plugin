// 견본(메모) 시험: 내장 PostgreSQL 로 실제 SQL 까지 실행한다. 내 업무로 바꿀 때 이 파일과 web.test.tsx 를 바꾼다.
import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { createApiRouter } from '../server/app.ts';
import { loadConfig } from '../server/config.ts';
import { errorHandler } from '../server/http/errors.ts';

// 통합 서버처럼 다른 주소 아래에 붙여 시험한다.
async function serve(fn: (url: string) => Promise<void>) {
  const app = express();
  app.use('/api/demo', createApiRouter(loadConfig({})));
  app.use(errorHandler);
  const server = app.listen(0);
  await new Promise((r) => server.once('listening', r));
  try { await fn(`http://127.0.0.1:${(server.address() as { port: number }).port}/api/demo/memos`); } finally { server.closeAllConnections(); server.close(); }
}
const post = (url: string, body: string) => fetch(url, { method: 'POST', body, headers: { 'content-type': 'application/json' } });

test('추가한 메모가 목록에 남고 ID 는 문자열이다', async () => {
  await serve(async (url) => {
    assert.deepEqual(await (await fetch(url)).json(), { rows: [] });
    const created = await post(url, '{"text":" 첫 메모 "}');
    assert.equal(created.status, 201);
    assert.deepEqual(await created.json(), { id: '1', text: '첫 메모' });
    assert.deepEqual(await (await fetch(url)).json(), { rows: [{ id: '1', text: '첫 메모' }] });
  });
});

test('잘못된 입력은 400 과 이유를 준다', async () => {
  await serve(async (url) => {
    for (const body of ['{"text":"  "}', '{"text":1}', '{}', JSON.stringify({ text: '가'.repeat(101) })]) {
      const r = await post(url, body);
      assert.equal(r.status, 400);
      assert.match(((await r.json()) as { error: string }).error, /1~100자/);
    }
    assert.equal((await post(url, '{깨진')).status, 400);
  });
});
