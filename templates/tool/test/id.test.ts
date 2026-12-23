import test from 'node:test';
import assert from 'node:assert/strict';
import { parseId } from '../server/domain/id.ts';

test('ID 는 bigint 범위의 숫자 문자열만 받고 그대로 돌려준다', () => {
  for (const ok of ['1', '9007199254740993', '9223372036854775807']) assert.equal(parseId(ok), ok);
  for (const no of [1, null, '', '0', '-1', '1.5', 'abc', '1 OR 1=1', '9223372036854775808']) assert.throws(() => parseId(no), /없는 대상/);
});
