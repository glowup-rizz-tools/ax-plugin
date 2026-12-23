import { InputError } from './errors.ts';

const MAX_ID = 9223372036854775807n; // bigint 의 가장 큰 값

// 주소나 요청으로 받은 ID 를 확인한다. 숫자로 바꾸지 않고 문자열 그대로 돌려준다.
export function parseId(value: unknown): string {
  if (typeof value === 'string' && /^[1-9]\d{0,18}$/.test(value) && BigInt(value) <= MAX_ID) return value;
  throw new InputError('없는 대상입니다', 404);
}
