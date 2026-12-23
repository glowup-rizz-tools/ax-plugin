// 오류 응답을 한곳에서 정한다. Express 5 는 async 처리기의 오류도 여기로 보낸다.
import type { ErrorRequestHandler, RequestHandler } from 'express';
import { InputError } from '../domain/errors.ts';

export const notFound: RequestHandler = (_req, res) => { res.status(404).json({ error: '없는 주소입니다' }); };

export const errorHandler: ErrorRequestHandler = (err: unknown, req, res, next) => {
  if (res.headersSent) return next(err);
  if (err instanceof InputError) return void res.status(err.status).json({ error: err.message });
  const status = (err as { status?: unknown } | null)?.status;
  if (typeof status === 'number' && status >= 400 && status < 500) return void res.status(status).json({ error: '요청 형식이 올바르지 않습니다' });
  // 원인은 기록에만 남긴다. 오류 문구에는 주소나 입력값이 들어 있을 수 있어 종류만 적는다.
  const { name, code } = (err ?? {}) as { name?: unknown; code?: unknown };
  console.error(JSON.stringify({ level: 'error', method: req.method, path: req.baseUrl, name, code }));
  res.status(500).json({ error: '서버에서 처리하지 못했습니다. 잠시 뒤 다시 해 보세요' });
};
