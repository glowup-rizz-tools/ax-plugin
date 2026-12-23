// 배포할 때 시작하는 파일. platform/gate.mjs 가 띄운다.
import { createApp } from './app.ts';
import { loadConfig } from './config.ts';

const config = loadConfig();
createApp(config).listen(config.port, config.host);
