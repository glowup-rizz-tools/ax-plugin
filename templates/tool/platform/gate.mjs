// 접근 게이트(보호 파일). 배포 주소는 인터넷에 열려 있으므로, 회사 로그인을 마치고 이 도구의 입장 권한이 있는 사람만 앱에 닿게 한다.
// 컨테이너 앞단에서 PORT(기본 3000)를 받고, 앱(server/main.ts)은 안쪽 포트에서 따로 띄운다.
// - 로그인: 회사 로그인 서버(LOGIN_ISSUER, OpenID Connect)로 보내고 돌아온 코드를 서버가 토큰으로 바꾼다(PKCE). 비밀키는 쓰지 않는다.
// - 클라이언트 이름 = TOOL_ID. 입장 권한 = 토큰의 resource_access["<TOOL_ID>-api"].roles 에 있는 "access". 없으면 403이다.
// - 토큰이 끝날 때마다(보통 5분) 다시 받아 권한을 새로 확인한다. 퇴사나 권한 회수가 그때 반영된다.
// - 토큰은 이 프로세스의 메모리에만 둔다. 브라우저에는 뜻 없는 무작위 값만 쿠키로 준다. 재시작하면 다시 로그인으로 보낸다(서버 한 대 기준).
// - 로그아웃하면 다시 로그인을 누를 때까지 안내 화면에 머문다. 바로 로그인을 시작하면 회사 로그인이 남아 있을 때 곧장 다시 들어오기 때문이다.
// - LOGIN_ISSUER 나 도구 주소가 없으면 닫힌 채로 503이다(안전한 쪽).
// - 앱에는 확인한 회사 이메일을 x-ax-user 헤더로 알린다.
// - 사람이 로그인하지 않는 컴퓨터(값을 보내는 맥미니, 웹훅)는 PUSH_TOKEN 으로 /api/push/ 아래에만 닿는다. 로그인한 사람도 토큰 없이는 이 주소를 부를 수 없다.
// - 로그인 쿠키를 쓸 수 없는 프로그램(피그마 플러그인)은 PLUGIN_API=on 일 때만 /api/plugin/ 아래에 닿는다. 관문은 신원을 확인하지 않고 넘기며, 앱이 사람마다 준 토큰을 확인한다.
// 의존성 없음(Node 표준 모듈만).
import http from 'node:http';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const GATE_PORT = Number(process.env.PORT || 3000);
const APP_PORT = GATE_PORT === 3001 ? 3002 : 3001;
const WRITE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const IDLE_MS = 12 * 60 * 60 * 1000; // 이 시간 동안 쓰지 않은 로그인은 지운다
const PUSH_PATH = /^\/api\/push(\/[\w-]+)+$/; // 점, % 를 받지 않아 다른 주소로 새지 않는다
const PUSH_ZONE = /^\/api\/push(\/|$)/i; // 앱은 대소문자와 끝의 / 를 무시하므로, 모양이 다른 주소가 로그인 길로 넘어가지 않게 넓게 잡는다
const PLUGIN_PATH = /^\/api\/plugin(\/[\w-]+)+$/;
const PLUGIN_ZONE = /^\/api\/plugin(\/|$)/i;
const PLUGIN_ASK = { 'access-control-allow-methods': 'GET, POST, PUT, DELETE', 'access-control-allow-headers': 'authorization, content-type', 'access-control-max-age': '600' };
const LOGIN_SECONDS = 600; // 로그인 화면에 머물 수 있는 시간
const RENEW_BEFORE_MS = 10_000;
const NO_STORE = { 'cache-control': 'no-store' };
const TEXT = { 'content-type': 'text/plain; charset=utf-8', ...NO_STORE };

class LoginEnded extends Error {} // 로그인 서버가 "끝난 로그인"이라고 답함
class NoAccess extends Error {} // 로그인은 됐지만 이 도구의 입장 권한이 없음

const sha = (s) => crypto.createHash('sha256').update(s).digest();
const random = () => crypto.randomBytes(32).toString('base64url');
const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const claims = (jwt) => JSON.parse(Buffer.from(String(jwt).split('.')[1] ?? '', 'base64url').toString('utf8'));

// https 주소만 받는다. 내 컴퓨터(시험)만 http 를 허용한다. 맞지 않으면 null.
function safeUrl(value) {
  try {
    const u = new URL(value);
    const local = u.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(u.hostname);
    return u.protocol === 'https:' || local ? u : null;
  } catch { return null; }
}

function readCookies(header = '') {
  return Object.fromEntries(header.split(';').map((c) => c.trim()).filter(Boolean).map((c) => { const i = c.indexOf('='); return [c.slice(0, i), c.slice(i + 1)]; }));
}

export function createGate({ env = process.env, upstream = { host: '127.0.0.1', port: APP_PORT }, now = Date.now } = {}) {
  const issuer = safeUrl(env.LOGIN_ISSUER) ? env.LOGIN_ISSUER.replace(/\/+$/, '') : null;
  const base = safeUrl(env.TOOL_URL || (env.RAILWAY_PUBLIC_DOMAIN ? `https://${env.RAILWAY_PUBLIC_DOMAIN}` : ''))?.origin ?? null;
  const clientId = env.TOOL_ID || '';
  const configured = Boolean(issuer && base && clientId);
  const pushToken = (env.PUSH_TOKEN ?? '').length >= 32 ? env.PUSH_TOKEN : null;
  const hasPlugin = env.PLUGIN_API === 'on';
  const secure = Boolean(base?.startsWith('https:'));
  const SESSION = secure ? '__Host-ax_session' : 'ax_session';
  const LOGIN = secure ? '__Host-ax_login' : 'ax_login';
  const LEFT = secure ? '__Host-ax_left' : 'ax_left'; // 스스로 로그아웃했다는 표시. 다시 로그인하면 지운다
  const redirectUri = `${base}/auth/callback`;
  const sessions = new Map(); // 쿠키 값 → { sub, email, idToken, refreshToken, expiresAt, usedAt, renewing }
  let ready = false;
  let metaPromise = null;

  setInterval(() => { for (const [id, s] of sessions) if (now() - s.usedAt > IDLE_MS) sessions.delete(id); }, 60_000).unref();

  const cookie = (name, value, maxAge) => `${name}=${value}; Path=/; HttpOnly; SameSite=Lax${secure ? '; Secure' : ''}${maxAge === undefined ? '' : `; Max-Age=${maxAge}`}`;
  // 이 도구 안의 화면 주소만 돌려준다. 다른 사이트나 관문 주소면 첫 화면.
  const screen = (value) => {
    try {
      const u = new URL(value, base);
      const path = u.pathname + u.search;
      return u.origin === base && !u.pathname.startsWith('/auth/') && path.length <= 1000 ? path : '/';
    } catch { return '/'; }
  };
  const page = (res, status, message, headers = {}, link = { href: '/', label: '다시 시도' }) => {
    res.writeHead(status, { 'content-type': 'text/html; charset=utf-8', ...NO_STORE, ...headers });
    res.end(`<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>로그인</title><body style="font-family:sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem;line-height:1.6"><p>${escapeHtml(message)}</p><p><a href="${escapeHtml(link.href)}">${link.label}</a></p></body></html>`);
  };

  // 로그인 서버의 주소 목록. 한 번 받아 두고, 실패하면 다음 요청에서 다시 받는다.
  const meta = () => (metaPromise ??= (async () => {
    const r = await fetch(`${issuer}/.well-known/openid-configuration`, { signal: AbortSignal.timeout(10_000), redirect: 'error' });
    if (!r.ok) throw new Error(`로그인 서버 응답 ${r.status}`);
    const m = await r.json();
    if (m.issuer !== issuer || !safeUrl(m.authorization_endpoint) || !safeUrl(m.token_endpoint)) throw new Error('로그인 서버 정보가 설정과 다릅니다');
    return m;
  })().catch((e) => { metaPromise = null; throw e; }));

  // 토큰은 로그인 서버에서 암호화된 연결로 직접 받으므로 내용만 확인한다(OpenID Connect Core 3.1.3.7의 6번).
  async function requestTokens(params, check) {
    const r = await fetch((await meta()).token_endpoint, { method: 'POST', body: new URLSearchParams({ client_id: clientId, ...params }), signal: AbortSignal.timeout(10_000), redirect: 'error' });
    const t = await r.json().catch(() => ({}));
    if (!r.ok) throw t.error === 'invalid_grant' ? new LoginEnded() : new Error(`로그인 서버 토큰 응답 ${r.status}`);
    const a = claims(t.access_token);
    if (a.iss !== issuer || a.azp !== clientId || !a.sub || !(a.exp * 1000 > now())) throw new Error('받은 토큰이 이 도구의 것이 아닙니다');
    check?.(t, a);
    const email = typeof a.email === 'string' ? a.email.trim().toLowerCase() : '';
    if (!email) throw new Error('토큰에 이메일이 없습니다');
    if (!a.resource_access?.[`${clientId}-api`]?.roles?.includes('access')) throw new NoAccess(email);
    return { sub: a.sub, email, idToken: t.id_token, refreshToken: t.refresh_token, expiresAt: a.exp * 1000 };
  }

  // 로그인한 사람을 돌려준다. 로그인이 없거나 끝났거나 권한이 없어졌으면 null.
  async function currentUser(id) {
    const s = sessions.get(id);
    if (!s) return null;
    s.usedAt = now();
    if (s.expiresAt - now() > RENEW_BEFORE_MS) return s.email;
    // 갱신표는 한 번만 쓸 수 있으므로, 동시에 온 요청은 같은 갱신을 기다린다.
    s.renewing ??= (async () => {
      if (!s.refreshToken) throw new LoginEnded();
      Object.assign(s, await requestTokens({ grant_type: 'refresh_token', refresh_token: s.refreshToken }, (_t, a) => { if (a.sub !== s.sub) throw new LoginEnded(); }));
    })().finally(() => { s.renewing = null; });
    try { await s.renewing; } catch (e) {
      if (e instanceof LoginEnded || e instanceof NoAccess) { sessions.delete(id); return null; }
      throw e;
    }
    return s.email;
  }

  async function startLogin(path, res) {
    const m = await meta();
    const next = path.length <= 1000 ? path : '/';
    const login = { state: random(), nonce: random(), verifier: random(), next };
    const q = new URLSearchParams({
      client_id: clientId, response_type: 'code', scope: 'openid', redirect_uri: redirectUri, state: login.state, nonce: login.nonce,
      code_challenge: crypto.createHash('sha256').update(login.verifier).digest('base64url'), code_challenge_method: 'S256',
    });
    res.writeHead(303, { ...NO_STORE, location: `${m.authorization_endpoint}?${q}`, 'set-cookie': cookie(LOGIN, Buffer.from(JSON.stringify(login)).toString('base64url'), LOGIN_SECONDS) });
    res.end();
  }

  async function finishLogin(url, cookies, res) {
    const clear = cookie(LOGIN, '', 0);
    let login = {};
    try { login = JSON.parse(Buffer.from(cookies[LOGIN] ?? '', 'base64url').toString('utf8')); } catch { /* 아래에서 거절한다 */ }
    const q = url.searchParams;
    if (!login.state || q.get('state') !== login.state) return page(res, 400, '로그인 시간이 지났거나 다른 창에서 로그인을 새로 시작했습니다.', { 'set-cookie': clear });
    if (!q.get('code')) return page(res, 400, '로그인을 마치지 못했습니다.', { 'set-cookie': clear });
    try {
      const user = await requestTokens({ grant_type: 'authorization_code', code: q.get('code'), redirect_uri: redirectUri, code_verifier: login.verifier }, (t) => {
        const i = claims(t.id_token);
        if (i.nonce !== login.nonce || i.iss !== issuer || ![i.aud].flat().includes(clientId)) throw new LoginEnded();
      });
      sessions.delete(cookies[SESSION]);
      const id = random();
      sessions.set(id, { ...user, usedAt: now(), renewing: null });
      const next = typeof login.next === 'string' && login.next.startsWith('/') ? login.next : '/';
      res.writeHead(303, { ...NO_STORE, location: base + next, 'set-cookie': [clear, cookie(LEFT, '', 0), cookie(SESSION, id)] }); // 앞에 base 를 붙여 다른 사이트로 나가지 않게 한다
      res.end();
    } catch (e) {
      if (e instanceof NoAccess) return page(res, 403, `${e.message} 계정은 이 도구를 쓸 권한이 없습니다. 도구 담당자에게 요청하세요.`, { 'set-cookie': clear });
      if (e instanceof LoginEnded) return page(res, 400, '로그인을 마치지 못했습니다.', { 'set-cookie': clear });
      throw e;
    }
  }

  async function logout(req, cookies, res) {
    const s = sessions.get(cookies[SESSION]);
    sessions.delete(cookies[SESSION]);
    const end = safeUrl((await meta().catch(() => null))?.end_session_endpoint);
    const q = new URLSearchParams({ client_id: clientId, post_logout_redirect_uri: `${base}/`, ...(s?.idToken ? { id_token_hint: s.idToken } : {}) });
    res.writeHead(303, { ...NO_STORE, location: end ? `${end.href}?${q}` : `${base}/`, 'set-cookie': [cookie(SESSION, '', 0), cookie(LEFT, encodeURIComponent(screen(req.headers.referer ?? '/')))] }); // 보던 화면을 적어 둔다
    res.end();
  }

  function proxy(req, res, user, isPlugin = false) {
    const headers = {};
    for (const [k, v] of Object.entries(req.headers)) {
      const name = k.toLowerCase();
      if (isPlugin && name === 'authorization') { headers[k] = v; continue; }
      if (isPlugin && name === 'cookie') continue;
      if (name === 'authorization' || name === 'x-ax-user') continue; // 방문자가 지어낸 신원은 앱에 넘기지 않는다
      if (name === 'cookie') { // 로그인 쿠키는 앱에 넘기지 않는다
        const rest = String(v).split(';').map((c) => c.trim()).filter((c) => c && ![SESSION, LOGIN, LEFT].includes(c.split('=')[0]));
        if (rest.length) headers[k] = rest.join('; ');
        continue;
      }
      headers[k] = v;
    }
    if (user) headers['x-ax-user'] = user;
    const up = http.request({ host: upstream.host, port: upstream.port, method: req.method, path: req.url, headers }, (ur) => {
      res.writeHead(ur.statusCode ?? 502, ur.headers);
      ur.pipe(res);
    });
    up.on('error', () => { if (!res.headersSent) res.writeHead(502, TEXT); res.end('앱에 연결할 수 없습니다'); });
    res.on('close', () => up.destroy()); // 방문자가 중간에 끊으면 앱으로 간 요청도 끝낸다
    req.pipe(up);
  }

  const refuse = (res, status, error) => { res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', ...NO_STORE }); res.end(JSON.stringify({ error })); };

  async function handler(req, res) {
    const isPlugin = hasPlugin && PLUGIN_ZONE.test((req.url ?? '/').split('?')[0]);
    if (isPlugin) res.setHeader('access-control-allow-origin', '*'); // 막힌 까닭도 플러그인이 읽을 수 있게 한다
    if (isPlugin && req.method === 'OPTIONS') { res.writeHead(204, PLUGIN_ASK); return res.end(); }
    if (!ready) { res.writeHead(503, { ...TEXT, 'retry-after': '2' }); return res.end('시작하는 중입니다'); }
    const path = (req.url ?? '/').split('?')[0];
    if (!path.startsWith('/') || /[\\#]/.test(path)) return refuse(res, 400, '주소 모양이 다릅니다');
    if (path === '/healthz') return proxy(req, res, null); // 상태 확인은 로그인 없이
    if (!configured) { res.writeHead(503, TEXT); return res.end('회사 로그인(LOGIN_ISSUER)이나 도구 주소가 설정되지 않아 닫혀 있습니다'); }
    if (PLUGIN_ZONE.test(path)) {
      if (!isPlugin || !PLUGIN_PATH.test(path)) return refuse(res, 404, '없는 주소입니다');
      return proxy(req, res, null, true);
    }
    const site = req.headers['sec-fetch-site'];
    const foreign = (site && site !== 'same-origin' && site !== 'none') || (req.headers.origin && req.headers.origin !== base);
    if (WRITE_METHODS.has(req.method ?? '') && foreign) return refuse(res, 403, '다른 사이트에서 보낸 요청은 받지 않습니다');
    if (PUSH_ZONE.test(path)) {
      if (!PUSH_PATH.test(path)) return refuse(res, 404, '주소 모양이 다릅니다. /api/push/이름 으로 보내세요');
      if (!pushToken) return refuse(res, 503, '값을 받을 준비가 되지 않았습니다(PUSH_TOKEN 32자 이상)');
      if (!crypto.timingSafeEqual(sha(req.headers.authorization ?? ''), sha(`Bearer ${pushToken}`))) return refuse(res, 401, '토큰이 맞지 않습니다');
      return proxy(req, res, 'push');
    }
    const cookies = readCookies(req.headers.cookie);
    const opening = req.method === 'GET' && (req.headers['sec-fetch-mode'] === 'navigate' || (req.headers.accept ?? '').includes('text/html'));
    try {
      if (path === '/auth/callback' && req.method === 'GET') return await finishLogin(new URL(base + req.url), cookies, res);
      if (path === '/auth/logout' && req.method === 'POST') return await logout(req, cookies, res);
      if (path === '/auth/login' && req.method === 'GET') return await startLogin(screen(new URL(base + req.url).searchParams.get('next') ?? '/'), res);
      const user = await currentUser(cookies[SESSION]);
      if (user) return proxy(req, res, user);
      if (opening && cookies[LEFT]) {
        let next = screen(base + req.url);
        if (next === '/' && cookies[LEFT].startsWith('%2F')) try { next = screen(decodeURIComponent(cookies[LEFT])); } catch { /* 첫 화면으로 간다 */ }
        return page(res, 200, '로그아웃했습니다. 회사 로그인은 이 브라우저에 남아 있을 수 있습니다. 여러 사람이 쓰는 컴퓨터라면 회사 시스템에서도 로그아웃해 주세요.', {}, { href: `/auth/login?next=${encodeURIComponent(next)}`, label: '다시 로그인' });
      }
      if (opening) return await startLogin(req.url, res);
      return refuse(res, 401, '로그인이 끝났습니다. 화면을 새로 고쳐 다시 로그인해 주세요');
    } catch (e) {
      console.error('[로그인]', e instanceof Error ? e.message : '알 수 없는 오류'); // 토큰과 코드는 남기지 않는다
      const message = '로그인 서버를 확인하지 못했습니다. 잠시 뒤 다시 시도해 주세요';
      return opening ? page(res, 503, message) : refuse(res, 503, message);
    }
  }

  return { handler, setReady: (v) => { ready = v; } };
}

function main() {
  const gate = createGate();
  const child = spawn(process.execPath, ['server/main.ts'], { env: { ...process.env, PORT: String(APP_PORT), HOST: '127.0.0.1' }, stdio: 'inherit' });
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
