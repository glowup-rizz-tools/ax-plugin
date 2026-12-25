// 조립(Composition root): 계층을 한곳에서 연결한다.
import express, { type Express, type RequestHandler, type Router } from 'express';
import type { Config } from './config.ts';
import { errorHandler, notFound } from './http/errors.ts';
import { createMemoRouter } from './http/memoRouter.ts';
import { staticFiles } from './http/staticFiles.ts';
import { createUserReader } from './http/user.ts';
import { createDb, type Db } from './repositories/db.ts';
import { createMemoRepository } from './repositories/memoRepository.ts';
import { createMemoService } from './services/memoService.ts';

// 이 도구의 API 묶음. 도구를 합칠 때 통합 서버가 app.use('/api/도구이름', createApiRouter(config)) 로 붙인다. 되풀이하는 작업이 있으면 startJobs 하나로 내보내 main.ts 가 부르게 한다.
export function createApiRouter(config: Config, db: Db = createDb(config)): Router {
  const userOf = createUserReader(config.production);
  const memos = createMemoService(createMemoRepository(db));
  const api = express.Router();
  api.use(express.json({ limit: '1mb' }));
  api.use('/memos', createMemoRouter(memos, userOf));
  return api;
}

export function createApp(config: Config, { web }: { web?: RequestHandler } = {}): Express {
  const app = express();
  const db = createDb(config);
  app.disable('x-powered-by');
  app.get('/healthz', (_req, res) => { res.status(db.isReady() ? 200 : 503).json({ ok: db.isReady(), tool: config.toolId, version: config.appVersion }); });
  app.use('/api', createApiRouter(config, db), notFound);
  app.use(web ?? staticFiles(config.webDir));
  app.use(errorHandler);
  return app;
}
