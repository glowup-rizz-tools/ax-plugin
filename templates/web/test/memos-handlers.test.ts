import test from 'node:test';
import assert from 'node:assert/strict';
import { createInMemoryMemoRepository } from '../src/repositories/memoRepository';
import { createMemoService } from '../src/services/memoService';
import { createMemosHandlers } from '../src/ui/memosHandlers';

function handlers() {
  const service = createMemoService(createInMemoryMemoRepository());
  return createMemosHandlers(() => service);
}

test('POST 로 추가하고 GET 으로 목록을 본다', async () => {
  const h = handlers();
  const created = await h.POST(new Request('http://x/api/memos', { method: 'POST', body: JSON.stringify({ text: '안녕' }) }));
  assert.equal(created.status, 201);
  const list = await h.GET();
  assert.deepEqual(await list.json(), { rows: [await created.json()] });
});

test('잘못된 입력은 400 과 안내 문구를 준다', async () => {
  const h = handlers();
  const r = await h.POST(new Request('http://x/api/memos', { method: 'POST', body: JSON.stringify({ text: '' }) }));
  assert.equal(r.status, 400);
  assert.match(((await r.json()) as { error: string }).error, /1~100자/);
  const broken = await h.POST(new Request('http://x/api/memos', { method: 'POST', body: '{깨짐' }));
  assert.equal(broken.status, 400);
});
