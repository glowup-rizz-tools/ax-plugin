import test from 'node:test';
import assert from 'node:assert/strict';
import { createInMemoryMemoRepository } from '../src/repositories/memoRepository';
import { createMemoService } from '../src/services/memoService';

test('메모를 추가하면 목록에 보인다', async () => {
  const service = createMemoService(createInMemoryMemoRepository());
  assert.deepEqual(await service.listMemos(), []);
  const created = await service.addMemo('  첫 메모  ');
  assert.equal(created.text, '첫 메모');
  assert.match(created.id, /^[0-9a-f-]{36}$/);
  assert.deepEqual(await service.listMemos(), [created]);
});

test('빈 메모와 100자가 넘는 메모는 거절한다', async () => {
  const service = createMemoService(createInMemoryMemoRepository());
  await assert.rejects(service.addMemo('   '), /1~100자/);
  await assert.rejects(service.addMemo('가'.repeat(101)), /1~100자/);
  await assert.rejects(service.addMemo(123), /1~100자/);
});
