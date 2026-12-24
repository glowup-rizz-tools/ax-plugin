// 접속한 사람의 회사 이메일. 앞단 로그인(platform/gate.mjs)이 확인해서 넘긴 값만 믿는다.
import type { Request } from 'express';
import { InputError } from '../domain/errors.ts';

export type UserReader = (req: Request) => string;

export function createUserReader(production: boolean): UserReader {
  return (req) => {
    const user = req.get('x-ax-user');
    if (user) return user;
    // pnpm run dev 에는 로그인이 없어 정해 둔 이름으로 적는다. 배포 환경에서는 거절한다.
    if (!production) return 'local@localhost';
    throw new InputError('로그인한 사람을 확인하지 못했습니다. 화면을 새로 고쳐 주세요', 401);
  };
}
