// 빌드한 화면(dist/)을 내보낸다. 파일이 아닌 주소는 첫 화면을 보내 화면 쪽에서 주소를 처리하게 한다.
import path from 'node:path';
import express, { type Router } from 'express';

export function staticFiles(webDir: string): Router {
  const router = express.Router();
  router.use('/assets', express.static(path.join(webDir, 'assets'), { immutable: true, maxAge: '1y', fallthrough: false }));
  router.use(express.static(webDir, { index: false }));
  router.use((req, res, next) => {
    if (req.method !== 'GET' && req.method !== 'HEAD') return next();
    res.set('cache-control', 'no-cache').sendFile('index.html', { root: webDir });
  });
  return router;
}
