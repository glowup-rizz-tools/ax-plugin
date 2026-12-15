// 플랫폼이 관리하는 접근 게이트(보호 파일: 직원이 올린 코드로 바꿀 수 없다).
// 컨테이너 앞단에서 포트 3000을 받고, 앱은 포트 3001에서 따로 띄운다(서버 전용 도구는 src/server.ts, 화면 도구는 Next.js server.js).
// - ALB 로그인(Cognito)은 "로그인했는가"만 확인한다. 이 게이트가 "이 도구를 열 수 있는 사람인가"를 확인한다.
// - 신원은 ALB가 붙이는 x-amzn-oidc-data(ES256 JWT)에서 읽는다. 서명·발급 ALB(signer)·만료를 확인하고
//   claims.email 이 env AX_TOOL_ALLOWED(쉼표 목록, 수집 서버가 배포 때 넣어 준다)에 있을 때만 앱으로 넘긴다.
// - 설정이 비어 있으면(AX_ALB_ARN, AX_TOOL_ALLOWED) 닫힌 채로 403이다(안전한 쪽).
// - 앱에는 검증된 이메일을 x-ax-user 헤더로만 알린다. 방문자의 x-amzn-oidc-* 헤더(액세스 토큰 포함)는 넘기지 않는다.
// 의존성 없음(Node 22 표준 모듈만).
import fs from 'node:fs';
import http from 'node:http';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const GATE_PORT = 3000;
const APP_PORT = 3001;
const PEM_TTL_MS = 60 * 60 * 1000;
const WRITE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

const DENIED_HTML = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>열 수 없는 도구</title></head>
<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem;line-height:1.6">
<h1 style="font-size:1.25rem">이 도구는 만든 사람만 열 수 있습니다</h1>
<p>다른 사람과 함께 쓰려면 담당자에게 공유를 요청하세요.</p>
</body></html>`;

const decode = (s) => Buffer.from(s, 'base64'); // 표준·URL 안전 base64, 패딩 유무를 모두 받는다

async function defaultFetchPem(region, kid) {
  const r = await fetch(`https://public-keys.auth.elb.${region}.amazonaws.com/${kid}`);
  return r.ok ? r.text() : null;
}

export function createGate({ env = process.env, fetchPem = defaultFetchPem, now = () => Date.now(), upstream = { host: '127.0.0.1', port: APP_PORT } } = {}) {
  const albArn = (env.AX_ALB_ARN ?? '').trim();
  // 회사 전체 공개 도구: AX_TOOL_OPEN=company 이면 허용 목록 없이 "회사 로그인(ALB 서명 확인)을 한 직원"이면 통과한다. 서명자·서명·만료 확인은 그대로다.
  // 이 값은 서버가 배포 때 넣고(관리자만 설정), 비어 있으면 아래 허용 목록 방식이다.
  const open = (env.AX_TOOL_OPEN ?? '').trim() === 'company';
  const allowed = new Set((env.AX_TOOL_ALLOWED ?? '').split(',').map((x) => x.trim().toLowerCase()).filter(Boolean));
  const pemCache = new Map(); // kid → { pem, at }
  let ready = false;

  async function getPem(region, kid) {
    const hit = pemCache.get(kid);
    if (hit && now() - hit.at < PEM_TTL_MS) return hit.pem;
    const pem = await fetchPem(region, kid);
    if (!pem) return null;
    pemCache.set(kid, { pem, at: now() });
    return pem;
  }

  // 통과하면 소문자 이메일, 아니면 null
  async function identify(token) {
    try {
      if (!albArn || (allowed.size === 0 && !open) || typeof token !== 'string') return null;
      const parts = token.split('.');
      if (parts.length !== 3) return null;
      const header = JSON.parse(decode(parts[0]).toString('utf8'));
      if (header.alg !== 'ES256' || header.signer !== albArn || !/^[A-Za-z0-9-]{1,64}$/.test(header.kid ?? '')) return null;
      const region = String(header.signer).split(':')[3] ?? '';
      if (!/^[a-z0-9-]{3,30}$/.test(region)) return null;
      const pem = await getPem(region, header.kid);
      if (!pem) return null;
      const ok = crypto.verify('SHA256', Buffer.from(`${parts[0]}.${parts[1]}`), { key: crypto.createPublicKey(pem), dsaEncoding: 'ieee-p1363' }, decode(parts[2]));
      if (!ok) return null;
      const claims = JSON.parse(decode(parts[1]).toString('utf8'));
      if (!(Number(claims.exp) > now() / 1000)) return null;
      const email = String(claims.email ?? '').trim().toLowerCase();
      return email && (open || allowed.has(email)) ? email : null;
    } catch {
      return null;
    }
  }

  const deny = (res) => { res.writeHead(403, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' }); res.end(DENIED_HTML); };

  function proxy(req, res, user) {
    const headers = {};
    for (const [k, v] of Object.entries(req.headers)) {
      const name = k.toLowerCase();
      if (name.startsWith('x-amzn-oidc-') || name === 'x-ax-user') continue;
      headers[k] = v;
    }
    if (user) headers['x-ax-user'] = user;
    const up = http.request({ host: upstream.host, port: upstream.port, method: req.method, path: req.url, headers }, (ur) => {
      res.writeHead(ur.statusCode ?? 502, ur.headers);
      ur.pipe(res);
    });
    up.on('error', () => { if (!res.headersSent) res.writeHead(502, { 'content-type': 'text/plain; charset=utf-8' }); res.end('앱에 연결할 수 없습니다'); });
    req.pipe(up);
  }

  async function handler(req, res) {
    if (!ready) { res.writeHead(503, { 'content-type': 'text/plain; charset=utf-8', 'retry-after': '2' }); return res.end('시작하는 중입니다'); }
    const path = (req.url ?? '/').split('?')[0];
    if (path === '/healthz') return proxy(req, res, null); // ALB 헬스체크는 신원 헤더가 없다
    const user = await identify(req.headers['x-amzn-oidc-data']);
    if (!user) return deny(res);
    const site = req.headers['sec-fetch-site'];
    if (WRITE_METHODS.has(req.method ?? '') && site && site !== 'same-origin' && site !== 'none') return deny(res);
    return proxy(req, res, user);
  }

  return { handler, setReady: (v) => { ready = Boolean(v); } };
}

// 직접 실행할 때만: 앱을 자식으로 띄우고 준비되면 요청을 받는다.
async function main() {
  const gate = createGate();
  // 앱 실행 방식: 화면 도구(Next.js standalone 빌드)는 server.js, 서버 전용 도구는 src/server.ts.
  // Next 는 HOSTNAME 환경 변수(쿠버네티스에서는 파드 이름)로 주소를 잡으므로, 게이트가 접속하는 127.0.0.1 로 고정한다.
  const nextServer = fs.existsSync('server.js');
  const appArgs = nextServer ? ['server.js'] : ['--experimental-strip-types', 'src/server.ts'];
  const child = spawn(process.execPath, appArgs, { env: { ...process.env, PORT: String(APP_PORT), ...(nextServer ? { HOSTNAME: '127.0.0.1' } : {}) }, stdio: 'inherit' });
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
