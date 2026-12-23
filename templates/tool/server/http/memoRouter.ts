// http 계층: 요청을 읽고 응답 모양을 정하는 일만 한다. 업무 규칙은 services 에 둔다.
import { Router } from 'express';
import type { Memo } from '../domain/memo.ts';
import type { MemoService } from '../services/memoService.ts';
import type { UserReader } from './user.ts';

// 화면에 필요한 값만 골라 보낸다(DB 행을 그대로 보내지 않는다).
const toResponse = (m: Memo) => ({ id: m.id, text: m.text });

export function createMemoRouter(memos: MemoService, userOf: UserReader): Router {
  const router = Router();
  router.get('/', async (_req, res) => { res.json({ rows: (await memos.list()).map(toResponse) }); });
  router.post('/', async (req, res) => {
    const body = (req.body ?? {}) as { text?: unknown };
    res.status(201).json(toResponse(await memos.add(body.text, userOf(req))));
  });
  return router;
}
