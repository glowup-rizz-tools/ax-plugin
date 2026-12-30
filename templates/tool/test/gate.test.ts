import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import http from 'node:http';
import net from 'node:net';
import { createGate } from '../platform/gate.mjs';

const listen = async (handler: http.RequestListener) => {
  const server = http.createServer(handler).listen(0, '127.0.0.1');
  await new Promise((r) => server.once('listening', r));
  return { url: `http://127.0.0.1:${(server.address() as { port: number }).port}`, close: () => { server.closeAllConnections(); server.close(); } };
};
const jwt = (o: object) => `x.${Buffer.from(JSON.stringify(o)).toString('base64url')}.x`;
const cookiesOf = (r: Response) => r.headers.getSetCookie().map((c) => c.split(';')[0]!).filter((c) => !c.endsWith('=')).join('; ');

// 가짜 로그인 서버와 앱을 띄우고 그 앞에 게이트를 세운다. sso 의 값을 바꿔 상황을 만든다.
async function setup({ env = {}, ready = true }: { env?: Record<string, string>; ready?: boolean } = {}) {
  const sso = { roles: ['access'], azp: 'demo', nonce: '', down: false, ended: false, renewals: 0, form: new URLSearchParams() };
  const clock = { now: Date.now() };
  const seen: http.IncomingHttpHeaders[] = [];
  const app = await listen((req, res) => { seen.push(req.headers); res.end('ok'); });
  const idp = await listen(async (req, res) => {
    if (sso.down) { res.writeHead(500); return res.end(); }
    if (req.url!.startsWith('/.well-known/')) return res.end(JSON.stringify({ issuer: idp.url, authorization_endpoint: `${idp.url}/auth`, token_endpoint: `${idp.url}/token`, end_session_endpoint: `${idp.url}/logout` }));
    let body = ''; for await (const c of req) body += c;
    sso.form = new URLSearchParams(body);
    if (sso.form.get('grant_type') === 'refresh_token') sso.renewals += 1;
    if (sso.ended) { res.writeHead(400); return res.end('{"error":"invalid_grant"}'); }
    const user = { iss: idp.url, sub: 'u1', azp: sso.azp, email: 'Kim@X.com', exp: clock.now / 1000 + 300, resource_access: { 'demo-api': { roles: sso.roles } } };
    return res.end(JSON.stringify({ access_token: jwt(user), id_token: jwt({ iss: idp.url, aud: 'demo', nonce: sso.nonce }), refresh_token: `r${sso.renewals}` }));
  });
  let gate: ReturnType<typeof createGate>;
  const front = await listen((q, s) => { gate.handler(q, s).catch(() => s.end()); });
  gate = createGate({ env: { LOGIN_ISSUER: idp.url, TOOL_URL: front.url, TOOL_ID: 'demo', ...env }, upstream: { host: '127.0.0.1', port: Number(new URL(app.url).port) }, now: () => clock.now });
  gate.setReady(ready);
  const get = (path: string, headers: Record<string, string> = {}, init: RequestInit = {}) => fetch(front.url + path, { redirect: 'manual', headers, ...init });
  const open = (path: string, cookie = '') => get(path, { accept: 'text/html', cookie });
  // 로그인을 시작해 로그인 서버에서 돌아온 것까지 흉내 낸다.
  const login = async (path = '/x?a=1') => {
    const start = await open(path);
    const q = new URL(start.headers.get('location')!).searchParams;
    sso.nonce = q.get('nonce')!;
    return { q, back: await get(`/auth/callback?code=c1&state=${q.get('state')}`, { cookie: cookiesOf(start) }) };
  };
  return { sso, clock, seen, front, idp, get, open, login, close: () => { front.close(); idp.close(); app.close(); } };
}

test('로그인하면 처음 열려던 화면으로 돌아가고, 앱에는 확인된 이메일만 전달된다', async () => {
  const t = await setup();
  try {
    const { q, back } = await t.login();
    assert.equal(q.get('client_id'), 'demo');
    assert.equal(q.get('redirect_uri'), `${t.front.url}/auth/callback`);
    assert.equal(crypto.createHash('sha256').update(t.sso.form.get('code_verifier')!).digest('base64url'), q.get('code_challenge'));
    assert.equal(back.status, 303);
    assert.equal(back.headers.get('location'), `${t.front.url}/x?a=1`);
    assert.match(back.headers.getSetCookie().join('\n'), /ax_session=[\w-]{43}; Path=\/; HttpOnly; SameSite=Lax/);
    const r = await t.get('/x', { cookie: `${cookiesOf(back)}; theme=dark`, 'x-ax-user': 'attacker@x.com', authorization: 'Bearer z' });
    assert.equal(r.status, 200);
    assert.equal(t.seen[0]!['x-ax-user'], 'kim@x.com');
    assert.equal(t.seen[0]!.cookie, 'theme=dark');
    assert.equal(t.seen[0]!.authorization, undefined);
  } finally { t.close(); }
});

test('로그인하지 않으면 화면은 로그인으로 보내고 API 는 401 이며 앱에 닿지 않는다', async () => {
  const t = await setup();
  try {
    const r = await t.open('/');
    assert.equal(r.status, 303);
    assert.ok(r.headers.get('location')!.startsWith(`${t.idp.url}/auth?`));
    for (const cookie of ['', 'ax_session=guess', 'ax_session=__proto__']) assert.equal((await t.get('/api/memos', { cookie })).status, 401);
    assert.equal(t.seen.length, 0);
  } finally { t.close(); }
});

test('입장 권한이 없거나 다른 도구의 토큰이면 들어오지 못한다', async () => {
  const t = await setup();
  try {
    t.sso.roles = ['view'];
    const { back } = await t.login();
    assert.equal(back.status, 403);
    assert.equal(cookiesOf(back), '');
    assert.match(await back.text(), /kim@x\.com 계정은 이 도구를 쓸 권한이 없습니다/);
    Object.assign(t.sso, { roles: ['access'], azp: 'other' });
    assert.equal((await t.login()).back.status, 503);
  } finally { t.close(); }
});

test('시작하지 않은 로그인, 바뀐 state·nonce 는 거절하고 다른 사이트로 보내지 않는다', async () => {
  const t = await setup();
  try {
    assert.equal((await t.get('/auth/callback?code=c&state=s')).status, 400);
    const start = await t.open('/');
    assert.equal((await t.get('/auth/callback?code=c&state=wrong', { cookie: cookiesOf(start) })).status, 400);
    t.sso.nonce = 'wrong';
    const state = new URL(start.headers.get('location')!).searchParams.get('state');
    assert.equal((await t.get(`/auth/callback?code=c&state=${state}`, { cookie: cookiesOf(start) })).status, 400);
    assert.equal((await t.login('//evil.example/x')).back.headers.get('location'), `${t.front.url}//evil.example/x`);
  } finally { t.close(); }
});

test('토큰이 끝나면 한 번만 갱신하고, 권한 회수와 퇴사를 반영한다', async () => {
  const t = await setup();
  try {
    let cookie = cookiesOf((await t.login()).back);
    const later = () => { t.clock.now += 300_000; };
    later();
    const all = await Promise.all([1, 2, 3].map(() => t.get('/api/a', { cookie })));
    assert.deepEqual(all.map((r) => r.status), [200, 200, 200]);
    assert.equal(t.sso.renewals, 1);
    later(); t.sso.down = true; // 로그인 서버가 잠깐 멈추면 막되, 로그인은 지우지 않는다
    assert.equal((await t.get('/api/a', { cookie })).status, 503);
    t.sso.down = false; assert.equal((await t.get('/api/a', { cookie })).status, 200);
    later(); t.sso.roles = [];
    assert.equal((await t.get('/api/a', { cookie })).status, 401);
    t.sso.roles = ['access']; cookie = cookiesOf((await t.login()).back);
    later(); t.sso.ended = true;
    assert.equal((await t.get('/api/a', { cookie })).status, 401);
    t.sso.ended = false;
    assert.equal((await t.get('/api/a', { cookie })).status, 401); // 한 번 끝난 로그인은 되살아나지 않는다
  } finally { t.close(); }
});

test('로그아웃하면 쿠키를 가지고 있어도 들어오지 못한다', async () => {
  const t = await setup();
  try {
    const cookie = cookiesOf((await t.login()).back);
    const out = await t.get('/auth/logout', { cookie, referer: `${t.front.url}/creators?q=%ED%95%9C&p=2` }, { method: 'POST' });
    assert.equal(out.status, 303);
    assert.ok(out.headers.get('location')!.startsWith(`${t.idp.url}/logout?`));
    assert.equal((await t.get('/api/a', { cookie })).status, 401);
    // 돌아온 첫 화면과 새로 고침은 안내에 머물고, 다시 로그인을 눌러야 로그인으로 간다
    const left = cookiesOf(out);
    // 다시 로그인하면 보던 화면으로 간다. 다른 주소를 직접 열었으면 그 주소로 간다
    for (const [path, next] of [['/', '/creators?q=%ED%95%9C&p=2'], ['/', '/creators?q=%ED%95%9C&p=2'], ['/x', '/x']] as const) {
      const r = await t.open(path, left);
      assert.equal(r.status, 200);
      assert.match(await r.text(), new RegExp(`로그아웃했습니다.*href="/auth/login\\?next=${encodeURIComponent(next).replaceAll('.', '\\.')}">다시 로그인`, 's'));
    }
    assert.equal((await t.get('/api/a', { cookie: left })).status, 401);
    const again = await t.open(`/auth/login?next=${encodeURIComponent('/creators?p=2')}`, left);
    assert.ok(again.headers.get('location')!.startsWith(`${t.idp.url}/auth?`));
    const q = new URL(again.headers.get('location')!).searchParams; t.sso.nonce = q.get('nonce')!;
    const back = await t.get(`/auth/callback?code=c1&state=${q.get('state')}`, { cookie: `${left}; ${cookiesOf(again)}` });
    assert.equal(back.headers.get('location'), `${t.front.url}/creators?p=2`);
    assert.match(back.headers.getSetCookie().join('\n'), /ax_left=; .*Max-Age=0/); // 표시가 지워져 다음에는 바로 로그인으로 간다
    assert.equal((await t.open('/', cookiesOf(back))).status, 200);
    t.seen.length = 0; await t.get('/api/a', { cookie: `${cookiesOf(back)}; ax_left=1; theme=dark` });
    assert.equal(t.seen[0]!.cookie, 'theme=dark');
    // 다른 사이트, 관문 주소, 깨진 값은 첫 화면으로 간다
    for (const next of ['https://evil.example/x', '//evil.example/x', '/\\\\evil.example', 'javascript:alert(1)', '/auth/login', '/a\r\nset-cookie: x=1', '']) {
      const s = await t.open(`/auth/login?next=${encodeURIComponent(next)}`);
      const saved = JSON.parse(Buffer.from(cookiesOf(s).split('=')[1]!, 'base64url').toString('utf8')).next as string;
      assert.equal(new URL(t.front.url + saved).origin, t.front.url);
      assert.ok(['/', '/aset-cookie:%20x=1'].includes(saved), `${next} → ${saved}`);
    }
    for (const bad of ['%', '%2F%', '1', encodeURIComponent('//evil.example')]) assert.match(await (await t.open('/', `ax_left=${bad}`)).text(), /next=%2F"/);
    t.sso.down = true; // 로그인 서버가 멈춰도 로그아웃된다
    assert.equal((await t.get('/auth/logout', { cookie: cookiesOf(back) }, { method: 'POST' })).status, 303);
    assert.equal((await t.get('/api/a', { cookie: cookiesOf(back) })).status, 401);
  } finally { t.close(); }
});

test('로그인 설정이 없거나 https 가 아니면 닫힌다(healthz 만 예외), 준비 전에는 503', async () => {
  for (const [name, value] of [['LOGIN_ISSUER', ''], ['LOGIN_ISSUER', 'http://sso.example'], ['TOOL_URL', ''], ['TOOL_ID', '']] as const) {
    const t = await setup({ env: { [name]: value } });
    try {
      assert.equal((await t.open('/')).status, 503);
      assert.equal((await t.get('/healthz')).status, 200);
    } finally { t.close(); }
  }
  const s = await setup({ ready: false });
  try { assert.equal((await s.get('/healthz')).status, 503); } finally { s.close(); }
});

test('다른 사이트에서 보낸 쓰기 요청은 403', async () => {
  const t = await setup();
  try {
    const cookie = cookiesOf((await t.login()).back);
    const post = (h: Record<string, string>) => t.get('/', { cookie, ...h }, { method: 'POST', body: '{}' });
    assert.equal((await post({ 'sec-fetch-site': 'cross-site' })).status, 403);
    assert.equal((await post({ origin: 'https://evil.example' })).status, 403);
    assert.equal((await post({ 'sec-fetch-site': 'same-origin', origin: t.front.url })).status, 200);
  } finally { t.close(); }
});

test('사람이 로그인하지 않는 컴퓨터는 토큰으로 /api/push/ 에만 값을 보낼 수 있다', async () => {
  const token = 'k'.repeat(32);
  const t = await setup({ env: { PUSH_TOKEN: token } });
  try {
    const push = (path: string, auth: string, headers: Record<string, string> = {}) => t.get(path, { ...headers, ...(auth ? { authorization: auth } : {}) }, { method: 'POST', body: '{}' });
    assert.equal((await push('/api/push/sales', `Bearer ${token}`, { 'x-ax-user': 'attacker@x.com' })).status, 200);
    assert.equal(t.seen[0]!['x-ax-user'], 'push');
    assert.equal(t.seen[0]!.authorization, undefined);
    for (const auth of ['', 'Bearer ', `Bearer ${token}x`, token]) assert.equal((await push('/api/push/sales', auth)).status, 401);
    const cookie = cookiesOf((await t.login()).back);
    // fetch 는 보내기 전에 주소를 정리하므로 http.request 로 적은 그대로 보낸다
    const raw = (path: string, headers: Record<string, string>) => new Promise<number>((resolve, reject) => {
      const { hostname, port } = new URL(t.front.url);
      http.request({ hostname, port, path, method: 'POST', headers }, (r) => { r.resume(); resolve(r.statusCode ?? 0); }).on('error', reject).end('{}');
    });
    for (const path of ['/api/memos', '/api/pushy/x', '/x/api/push/a']) assert.equal(await raw(path, { authorization: `Bearer ${token}` }), 401, path);
    for (const path of ['/api/push', '/api/push/', '/api/push/sales/', '/API/push/sales', '/api/Push/sales', '/api/push//memos', '/api/push/../memos', '/api/push/x/../../memos', '/api/push/%2e%2e/memos'])
      for (const headers of [{ authorization: `Bearer ${token}` }, { cookie }] as Record<string, string>[]) assert.equal(await raw(path, headers), 404, path);
    for (const path of [`${t.front.url}/api/push/sales`, '/api/push\\sales#', '/api/push#x', '\\api/push/sales']) assert.equal(await raw(path, { cookie }), 400, path);
    assert.equal((await push('/api/push/sales', '', { cookie })).status, 401);
    assert.equal((await push('/api/push/sales', `Bearer ${token}`, { origin: 'https://evil.example' })).status, 403);
    assert.equal(t.seen.length, 1);
  } finally { t.close(); }
});

test('토큰이 없거나 짧으면 /api/push/ 는 닫혀 있다', async () => {
  for (const PUSH_TOKEN of ['', 'short']) {
    const t = await setup({ env: { PUSH_TOKEN } });
    try {
      assert.equal((await t.get('/api/push/sales', { authorization: `Bearer ${PUSH_TOKEN}` }, { method: 'POST' })).status, 503);
      assert.equal(t.seen.length, 0);
    } finally { t.close(); }
  }
});

test('피그마 플러그인은 켰을 때만 /api/plugin/ 에 닿고, 토큰은 앱이 확인하게 그대로 넘긴다', async () => {
  const t = await setup({ env: { PLUGIN_API: 'on' } });
  try {
    const figma = { origin: 'null', 'sec-fetch-site': 'cross-site' }, raw = (path: string, headers: Record<string, string>, method = 'POST') => new Promise<number>((resolve, reject) => {
      const { hostname, port } = new URL(t.front.url);
      http.request({ hostname, port, path, method, headers }, (r) => { r.resume(); resolve(r.statusCode ?? 0); }).on('error', reject).end('{}');
    });
    const cookie = cookiesOf((await t.login()).back);
    const r = await t.get('/api/plugin/figma/sheets', { ...figma, authorization: 'Bearer mine', 'x-ax-user': 'attacker@x.com', cookie: `${cookie}; theme=dark` }, { method: 'POST', body: '{}' });
    assert.equal(r.status, 200); assert.equal(r.headers.get('access-control-allow-origin'), '*'); assert.equal(r.headers.get('access-control-allow-credentials'), null);
    assert.equal(t.seen[0]!.authorization, 'Bearer mine'); assert.equal(t.seen[0]!['x-ax-user'], undefined); assert.equal(t.seen[0]!.cookie, undefined); // 로그인한 사람의 신원을 빌려 쓰지 못한다
    const ask = await t.get('/api/plugin/figma/sheets', { ...figma, 'access-control-request-method': 'PUT' }, { method: 'OPTIONS' });
    assert.equal(ask.status, 204); assert.match(ask.headers.get('access-control-allow-headers')!, /authorization/); assert.match(ask.headers.get('access-control-allow-methods')!, /PUT/); assert.equal(t.seen.length, 1);
    // 다른 주소는 전처럼 막는다. 모양을 바꾼 주소로 새지 않는다
    for (const path of ['/api/design-files', '/api/pluginx/a', '/x/api/plugin/a']) assert.equal(await raw(path, { authorization: 'Bearer mine' }), 401, path);
    assert.equal(await raw('/api/design-files', { ...figma, cookie }), 403); assert.equal((await t.get('/api/design-files', { cookie: '' })).headers.get('access-control-allow-origin'), null);
    for (const path of ['/api/plugin', '/api/plugin/', '/API/plugin/figma', '/api/Plugin/figma', '/api/plugin//cs', '/api/plugin/../cs', '/api/plugin/x/../../cs', '/api/plugin/%2e%2e/cs', '/api/plugin/figma/']) for (const headers of [{ authorization: 'Bearer mine' }, { cookie }] as Record<string, string>[]) assert.equal(await raw(path, headers), 404, path);
    assert.equal(await raw('/api/plugin\\figma', {}), 400); assert.equal(t.seen.length, 1);
  } finally { t.close(); }
});

test('플러그인 주소는 켜지 않으면 닫혀 있고, 켜도 준비 전에는 까닭을 알려 준다', async () => {
  for (const PLUGIN_API of ['', 'off', 'true']) {
    const t = await setup({ env: { PLUGIN_API } });
    try {
      const cookie = cookiesOf((await t.login()).back);
      for (const headers of [{ authorization: 'Bearer mine' }, { cookie }] as Record<string, string>[]) { const r = await t.get('/api/plugin/figma/sheets', headers); assert.equal(r.status, 404); assert.equal(r.headers.get('access-control-allow-origin'), null); }
      assert.equal(t.seen.length, 0);
    } finally { t.close(); }
  }
  const s = await setup({ env: { PLUGIN_API: 'on' }, ready: false });
  try { const r = await s.get('/api/plugin/figma/sheets', { origin: 'null' }); assert.equal(r.status, 503); assert.equal(r.headers.get('access-control-allow-origin'), '*'); assert.equal((await s.get('/api/plugin/figma/sheets', { origin: 'null' }, { method: 'OPTIONS' })).status, 204); } finally { s.close(); }
});

test('방문자가 중간에 끊으면 앱으로 간 요청도 끝낸다', async () => {
  const live = new Set<net.Socket>(), app = http.createServer((req, res) => { let size = 0; req.on('data', (d: Buffer) => { size += d.length; }); req.on('end', () => res.end(String(size))); }).on('connection', (c) => { live.add(c); c.on('close', () => live.delete(c)); }).listen(0, '127.0.0.1');
  await new Promise((r) => app.once('listening', r));
  const gate = createGate({ env: { LOGIN_ISSUER: 'http://127.0.0.1:1', TOOL_URL: 'http://127.0.0.1:2', TOOL_ID: 'demo', PLUGIN_API: 'on' }, upstream: { host: '127.0.0.1', port: (app.address() as { port: number }).port } }); gate.setReady(true);
  const front = await listen((q, s) => { gate.handler(q, s).catch(() => s.end()); }), port = Number(new URL(front.url).port), until = async (isDone: () => boolean) => { for (let n = 0; n < 200 && !isDone(); n++) await new Promise((r) => setTimeout(r, 10)); };
  try {
    const visitors = Array.from({ length: 10 }, () => { const c = net.connect(port, '127.0.0.1').on('error', () => {}); c.write('POST /api/plugin/figma/connect HTTP/1.1\r\nHost: x\r\nContent-Length: 500\r\n\r\n{'); return c; });
    await until(() => live.size === 10); assert.equal(live.size, 10);
    for (const c of visitors) c.destroy();
    await until(() => live.size === 0); assert.equal(live.size, 0);
    const sizes = [0, 1, 70_000, 300_000]; assert.deepEqual(await Promise.all(sizes.map(async (n) => (await fetch(`${front.url}/api/plugin/figma/x`, { method: 'POST', body: 'a'.repeat(n) })).text())), sizes.map(String)); // 끝까지 보낸 요청은 그대로 된다
  } finally { front.close(); app.closeAllConnections(); app.close(); }
});
