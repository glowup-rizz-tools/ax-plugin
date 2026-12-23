// 접근 게이트(보호 파일). 배포 주소는 인터넷에 열려 있으므로, 비밀번호를 아는 사람만 앱에 닿게 한다.
// 컨테이너 앞단에서 PORT(기본 3000)를 받고, 앱은 안쪽 포트에서 따로 띄운다(서버 전용 도구는 src/server.ts, 화면 도구는 Next.js server.js).
// - 브라우저 로그인 창(HTTP Basic): 사용자 이름 = 회사 이메일, 비밀번호 = 환경 변수 TOOL_PASSWORD.
// - TOOL_ALLOWED_EMAILS(쉼표 목록)를 넣으면 그 이메일만 통과한다. 비우면 비밀번호를 아는 모두가 통과한다.
// - TOOL_PASSWORD 가 없거나 16자보다 짧으면 닫힌 채로 503이다(안전한 쪽).
// - 앱에는 입력한 이메일을 x-ax-user 헤더로 알린다. 비밀번호를 함께 쓰는 방식이라 "본인이 맞는지"까지 증명하지는 않는다.
//   사람마다 권한이 달라야 하거나 개인정보·금액을 다루면 이 게이트만으로 부족하다(개발팀과 상의).
// 의존성 없음(Node 22 표준 모듈만).
import fs from 'node:fs';
import http from 'node:http';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const GATE_PORT = Number(process.env.PORT || 3000);
const APP_PORT = GATE_PORT === 3001 ? 3002 : 3001;
const MIN_PASSWORD = 16;
const FAIL_DELAY_MS = 500;
const WRITE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const EMAIL = /^[^\s@:]+@[^\s@:]+\.[^\s@:]+$/;
const TEXT = { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' };

const digest = (s) => crypto.createHash('sha256').update(s, 'utf8').digest();

export function createGate({ env = process.env, failDelayMs = FAIL_DELAY_MS, upstream = { host: '127.0.0.1', port: APP_PORT } } = {}) {
  const password = env.TOOL_PASSWORD ?? '';
  const configured = password.length >= MIN_PASSWORD;
  const expected = digest(password);
  const allowed = new Set((env.TOOL_ALLOWED_EMAILS ?? '').split(',').map((x) => x.trim().toLowerCase()).filter(Boolean));
  let ready = false;

  // 통과하면 소문자 이메일, 아니면 null
  function identify(header) {
    const m = /^Basic\s+([A-Za-z0-9+/=]+)$/i.exec(header ?? '');
    if (!m) return null;
    const raw = Buffer.from(m[1], 'base64').toString('utf8');
    const i = raw.indexOf(':');
    if (i < 0) return null;
    const email = raw.slice(0, i).trim().toLowerCase();
    const ok = crypto.timingSafeEqual(digest(raw.slice(i + 1)), expected);
    if (!ok || !EMAIL.test(email)) return null;
    return allowed.size === 0 || allowed.has(email) ? email : null;
  }

  function proxy(req, res, user) {
    const headers = {};
    for (const [k, v] of Object.entries(req.headers)) {
      const name = k.toLowerCase();
      if (name === 'authorization' || name === 'x-ax-user') continue; // 비밀번호와 방문자가 지어낸 신원은 앱에 넘기지 않는다
      headers[k] = v;
    }
    if (user) headers['x-ax-user'] = user;
    const up = http.request({ host: upstream.host, port: upstream.port, method: req.method, path: req.url, headers }, (ur) => {
      res.writeHead(ur.statusCode ?? 502, ur.headers);
      ur.pipe(res);
    });
    up.on('error', () => { if (!res.headersSent) res.writeHead(502, TEXT); res.end('앱에 연결할 수 없습니다'); });
    req.pipe(up);
  }

  async function handler(req, res) {
    if (!ready) { res.writeHead(503, { ...TEXT, 'retry-after': '2' }); return res.end('시작하는 중입니다'); }
    const path = (req.url ?? '/').split('?')[0];
    if (path === '/healthz') return proxy(req, res, null); // 상태 확인은 비밀번호 없이
    if (!configured) { res.writeHead(503, TEXT); return res.end(`접속 비밀번호(TOOL_PASSWORD, ${MIN_PASSWORD}자 이상)가 설정되지 않아 닫혀 있습니다`); }
    const user = identify(req.headers.authorization);
    if (!user) {
      if (req.headers.authorization) await new Promise((r) => setTimeout(r, failDelayMs)); // 마구 대입하기 어렵게 늦춘다
      res.writeHead(401, { ...TEXT, 'www-authenticate': 'Basic realm="company email + tool password", charset="UTF-8"' });
      return res.end('사용자 이름에 회사 이메일, 비밀번호에 도구 비밀번호를 입력하세요. 모르면 도구 담당자에게 물어보세요.');
    }
    const site = req.headers['sec-fetch-site'];
    if (WRITE_METHODS.has(req.method ?? '') && site && site !== 'same-origin' && site !== 'none') { res.writeHead(403, TEXT); return res.end('다른 사이트에서 보낸 요청은 받지 않습니다'); }
    return proxy(req, res, user);
  }

  return { handler, setReady: (v) => { ready = Boolean(v); } };
}

// 직접 실행할 때만: 앱을 자식으로 띄우고 준비되면 요청을 받는다.
async function main() {
  const gate = createGate();
  // Next 는 HOSTNAME 환경 변수로 주소를 잡으므로, 게이트가 접속하는 127.0.0.1 로 고정한다.
  const nextServer = fs.existsSync('server.js');
  const appArgs = nextServer ? ['server.js'] : ['--experimental-strip-types', 'src/server.ts'];
  const appEnv = { ...process.env, PORT: String(APP_PORT), ...(nextServer ? { HOSTNAME: '127.0.0.1' } : {}) };
  delete appEnv.TOOL_PASSWORD; // 접속 비밀번호는 앱에 넘기지 않는다
  const child = spawn(process.execPath, appArgs, { env: appEnv, stdio: 'inherit' });
  const server = http.createServer((req, res) => { gate.handler(req, res).catch(() => { if (!res.headersSent) res.writeHead(500); res.end(); }); });
  let stopping = false;
  const stop = (sig) => { if (stopping) return; stopping = true; child.kill(sig); server.close(); setTimeout(() => process.exit(0), 5000).unref(); };
  process.on('SIGTERM', () => stop('SIGTERM'));
  process.on('SIGINT', () => stop('SIGINT'));
  child.on('exit', (code) => process.exit(stopping ? 0 : (code ?? 1)));
  server.listen(GATE_PORT);
  const probe = () => {
    const r = http.get({ host: '127.0.0.1', port: APP_PORT, path: '/healthz', timeout: 1000 }, (resp) => {
      resp.resume();
      if (resp.statusCode === 200) gate.setReady(true); else setTimeout(probe, 500);
    });
    r.on('error', () => setTimeout(probe, 500));
    r.on('timeout', () => { r.destroy(); });
  };
  probe();
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) main();
