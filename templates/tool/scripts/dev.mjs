// 개발 서버(pnpm run dev): 화면(Vite)과 서버(Express)를 한 주소에서 함께 띄운다. 배포에는 쓰지 않는다.
// 화면을 고치면 바로 바뀌고, 서버 코드를 고치면 다시 시작한다(node --watch).
import http from 'node:http';
import { createServer } from 'vite';
import { createApp } from '../server/app.ts';
import { loadConfig } from '../server/config.ts';

const config = loadConfig();
const server = http.createServer();
// configLoader: 설정을 임시 파일로 바꿔 읽지 않게 한다. 임시 파일이 생기면 node --watch 가 끝없이 다시 시작한다.
const vite = await createServer({ configLoader: 'native', appType: 'spa', server: { middlewareMode: true, hmr: { server } } });
server.on('request', createApp(config, { web: vite.middlewares }));
server.listen(config.port, '127.0.0.1', () => console.log(`열기: http://localhost:${config.port}`));
