import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import http from 'node:http';
import { createGate } from '../platform/gate.mjs';

const ARN = 'arn:aws:elasticloadbalancing:ap-northeast-2:111122223333:loadbalancer/app/ax-tools/abc';
const KP = crypto.generateKeyPairSync('ec', { namedCurve: 'prime256v1' });
const OTHER = crypto.generateKeyPairSync('ec', { namedCurve: 'prime256v1' });
const PEM = KP.publicKey.export({ type: 'spki', format: 'pem' }).toString();
const NOW = 1_800_000_000_000;

// ALB 형식 흉내: 헤더·본문은 표준 base64(패딩 포함), 서명은 base64url(패딩 포함), 서명은 r||s
function jwt(claims: Record<string, unknown>, opts: { key?: crypto.KeyObject; signer?: string } = {}) {
  const header = Buffer.from(JSON.stringify({ typ: 'JWT', alg: 'ES256', kid: 'kid-1', signer: opts.signer ?? ARN })).toString('base64');
  const body = Buffer.from(JSON.stringify(claims)).toString('base64');
  const sig = crypto.sign('SHA256', Buffer.from(`${header}.${body}`), { key: opts.key ?? KP.privateKey, dsaEncoding: 'ieee-p1363' });
  const padded = sig.toString('base64url') + '='.repeat((4 - (sig.toString('base64url').length % 4)) % 4);
  return `${header}.${body}.${padded}`;
}

async function setup(env: Record<string, string>, ready = true) {
  const seen: http.IncomingHttpHeaders[] = [];
  const app = http.createServer((req, res) => { seen.push(req.headers); res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify({ path: req.url })); }).listen(0);
  const appPort = (app.address() as { port: number }).port;
  let pemCalls = 0;
  const gate = createGate({ env, now: () => NOW, upstream: { host: '127.0.0.1', port: appPort }, fetchPem: async () => { pemCalls += 1; return PEM; } });
  gate.setReady(ready);
  const server = http.createServer((q, s) => { gate.handler(q, s).catch(() => s.end()); }).listen(0);
  const base = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
  return { base, seen, pemCalls: () => pemCalls, close: () => { server.closeAllConnections(); server.close(); app.closeAllConnections(); app.close(); } };
}

const ENV = { AX_ALB_ARN: ARN, AX_TOOL_ALLOWED: 'kim@x.com, Admin@X.com' };
const good = (email = 'kim@x.com', exp = NOW / 1000 + 60) => jwt({ email, exp });

test('허용된 사람은 통과하고 앱에는 검증된 신원만 전달된다', async () => {
  const t = await setup(ENV);
  try {
    const r = await fetch(`${t.base}/sample?x=1`, { headers: { 'x-amzn-oidc-data': good(), 'x-amzn-oidc-accesstoken': 'SECRET', 'x-ax-user': 'attacker@x.com' } });
    assert.equal(r.status, 200);
    assert.deepEqual(await r.json(), { path: '/sample?x=1' });
    const h = t.seen[0]!;
    assert.equal(h['x-ax-user'], 'kim@x.com');           // 요청이 가져온 값은 지워지고 검증된 이메일로 대체
    assert.equal(h['x-amzn-oidc-accesstoken'], undefined); // 방문자 토큰은 앱에 넘기지 않는다
    assert.equal(h['x-amzn-oidc-data'], undefined);
  } finally { t.close(); }
});

test('이메일 대소문자는 구분하지 않고, 공개키는 한 번만 받아 캐시한다', async () => {
  const t = await setup(ENV);
  try {
    assert.equal((await fetch(`${t.base}/`, { headers: { 'x-amzn-oidc-data': good('ADMIN@x.com') } })).status, 200);
    assert.equal((await fetch(`${t.base}/`, { headers: { 'x-amzn-oidc-data': good('Kim@X.com') } })).status, 200);
    assert.equal(t.pemCalls(), 1);
  } finally { t.close(); }
});

test('목록에 없는 사람·헤더 없음·서명 불량·다른 ALB·만료는 403(한국어 안내)', async () => {
  const t = await setup(ENV);
  try {
    const cases: Record<string, Record<string, string>> = {
      '목록 밖': { 'x-amzn-oidc-data': good('other@x.com') },
      '헤더 없음': {},
      '서명 불량': { 'x-amzn-oidc-data': jwt({ email: 'kim@x.com', exp: NOW / 1000 + 60 }, { key: OTHER.privateKey }) },
      '다른 ALB': { 'x-amzn-oidc-data': jwt({ email: 'kim@x.com', exp: NOW / 1000 + 60 }, { signer: ARN.replace('abc', 'evil') }) },
      '만료': { 'x-amzn-oidc-data': good('kim@x.com', NOW / 1000 - 1) },
      '형식 오류': { 'x-amzn-oidc-data': 'a.b' },
    };
    for (const [name, headers] of Object.entries(cases)) {
      const r = await fetch(`${t.base}/`, { headers });
      assert.equal(r.status, 403, name);
      assert.match(await r.text(), /만든 사람만 열 수 있습니다/, name);
    }
    assert.equal(t.seen.length, 0);
  } finally { t.close(); }
});

test('다른 ALB가 서명한 것은 공개키를 받으러 가지도 않는다', async () => {
  const t = await setup(ENV);
  try {
    await fetch(`${t.base}/`, { headers: { 'x-amzn-oidc-data': jwt({ email: 'kim@x.com', exp: NOW / 1000 + 60 }, { signer: ARN.replace('abc', 'evil') }) } });
    assert.equal(t.pemCalls(), 0);
  } finally { t.close(); }
});

test('교차 사이트 쓰기 요청은 403, 같은 사이트와 직접 입력은 통과', async () => {
  const t = await setup(ENV);
  try {
    const h = { 'x-amzn-oidc-data': good(), 'content-type': 'application/json' };
    assert.equal((await fetch(`${t.base}/api/products`, { method: 'POST', body: '{}', headers: { ...h, 'sec-fetch-site': 'cross-site' } })).status, 403);
    assert.equal((await fetch(`${t.base}/api/products`, { method: 'POST', body: '{}', headers: { ...h, 'sec-fetch-site': 'same-site' } })).status, 403);
    assert.equal((await fetch(`${t.base}/api/products`, { method: 'POST', body: '{}', headers: { ...h, 'sec-fetch-site': 'same-origin' } })).status, 200);
    assert.equal((await fetch(`${t.base}/api/products`, { method: 'POST', body: '{}', headers: h })).status, 200);       // 헤더 없는 클라이언트
    assert.equal((await fetch(`${t.base}/`, { headers: { 'x-amzn-oidc-data': good(), 'sec-fetch-site': 'cross-site' } })).status, 200); // 읽기는 막지 않는다
  } finally { t.close(); }
});

test('/healthz는 신원 없이 통과하고 방문자 헤더는 앱에 넘기지 않는다', async () => {
  const t = await setup(ENV);
  try {
    const r = await fetch(`${t.base}/healthz`, { headers: { 'x-amzn-oidc-accesstoken': 'SECRET', 'x-ax-user': 'attacker@x.com' } });
    assert.equal(r.status, 200);
    assert.equal(t.seen[0]!['x-amzn-oidc-accesstoken'], undefined);
    assert.equal(t.seen[0]!['x-ax-user'], undefined);
  } finally { t.close(); }
});

test('설정이 비어 있으면 닫힌 채로 403이고(healthz만 예외), 준비 전에는 503', async () => {
  const closed = await setup({});
  try {
    assert.equal((await fetch(`${closed.base}/`, { headers: { 'x-amzn-oidc-data': good() } })).status, 403);
    assert.equal((await fetch(`${closed.base}/healthz`)).status, 200);
  } finally { closed.close(); }
  const noList = await setup({ AX_ALB_ARN: ARN });
  try { assert.equal((await fetch(`${noList.base}/`, { headers: { 'x-amzn-oidc-data': good() } })).status, 403); } finally { noList.close(); }
  const starting = await setup(ENV, false);
  try {
    assert.equal((await fetch(`${starting.base}/healthz`)).status, 503);
    assert.equal((await fetch(`${starting.base}/`, { headers: { 'x-amzn-oidc-data': good() } })).status, 503);
  } finally { starting.close(); }
});

const OPEN = { AX_ALB_ARN: ARN, AX_TOOL_OPEN: 'company' };

test('회사 전체 공개(AX_TOOL_OPEN=company): 허용 목록이 비어 있어도 회사 로그인한 직원은 통과하고 앱에는 검증된 신원만 전달된다', async () => {
  const t = await setup({ ...OPEN, AX_TOOL_ALLOWED: '' });
  try {
    const r = await fetch(`${t.base}/x`, { headers: { 'x-amzn-oidc-data': good('anyone@x.com'), 'x-amzn-oidc-accesstoken': 'SECRET', 'x-ax-user': 'attacker@x.com' } });
    assert.equal(r.status, 200);
    assert.equal(t.seen[0]!['x-ax-user'], 'anyone@x.com');
    assert.equal(t.seen[0]!['x-amzn-oidc-accesstoken'], undefined);
  } finally { t.close(); }
});

test('공개여도 로그인 증명은 그대로 확인한다: 헤더 없음·서명 불량·다른 ALB·만료·이메일 없음·ALB 설정 없음은 403', async () => {
  const t = await setup(OPEN);
  try {
    const h = (v?: string): RequestInit => ({ headers: v ? { 'x-amzn-oidc-data': v } : {} });
    assert.equal((await fetch(`${t.base}/`, h())).status, 403);
    assert.equal((await fetch(`${t.base}/`, h(jwt({ email: 'a@x.com', exp: NOW / 1000 + 60 }, { key: OTHER.privateKey })))).status, 403);
    assert.equal((await fetch(`${t.base}/`, h(jwt({ email: 'a@x.com', exp: NOW / 1000 + 60 }, { signer: 'arn:aws:elasticloadbalancing:ap-northeast-2:999:loadbalancer/app/other/zzz' })))).status, 403);
    assert.equal((await fetch(`${t.base}/`, h(jwt({ email: 'a@x.com', exp: NOW / 1000 - 1 })))).status, 403);
    assert.equal((await fetch(`${t.base}/`, h(jwt({ exp: NOW / 1000 + 60 })))).status, 403, '이메일 없는 토큰');
  } finally { t.close(); }
  const noArn = await setup({ AX_TOOL_OPEN: 'company' });
  try { assert.equal((await fetch(`${noArn.base}/`, { headers: { 'x-amzn-oidc-data': good('a@x.com') } })).status, 403, 'ALB 설정이 없으면 공개여도 닫힌다'); } finally { noArn.close(); }
});

test('공개가 아니면 기존대로 허용 목록만 통과하고, 허용 목록도 공개도 없으면 닫힌다', async () => {
  const listed = await setup({ AX_ALB_ARN: ARN, AX_TOOL_ALLOWED: 'kim@x.com' });
  try {
    assert.equal((await fetch(`${listed.base}/`, { headers: { 'x-amzn-oidc-data': good('kim@x.com') } })).status, 200);
    assert.equal((await fetch(`${listed.base}/`, { headers: { 'x-amzn-oidc-data': good('other@x.com') } })).status, 403);
  } finally { listed.close(); }
  const closed = await setup({ AX_ALB_ARN: ARN, AX_TOOL_ALLOWED: '', AX_TOOL_OPEN: '' });
  try { assert.equal((await fetch(`${closed.base}/`, { headers: { 'x-amzn-oidc-data': good('kim@x.com') } })).status, 403); } finally { closed.close(); }
  const wrong = await setup({ AX_ALB_ARN: ARN, AX_TOOL_ALLOWED: '', AX_TOOL_OPEN: 'everyone' });
  try { assert.equal((await fetch(`${wrong.base}/`, { headers: { 'x-amzn-oidc-data': good('kim@x.com') } })).status, 403, 'company 가 아닌 값은 공개로 보지 않는다'); } finally { wrong.close(); }
});

test('공개 도구도 다른 사이트에서 오는 쓰기 요청은 막는다(교차 사이트 보호 유지)', async () => {
  const t = await setup(OPEN);
  try {
    const r = await fetch(`${t.base}/x`, { method: 'POST', headers: { 'x-amzn-oidc-data': good('a@x.com'), 'sec-fetch-site': 'cross-site' } });
    assert.equal(r.status, 403);
  } finally { t.close(); }
});
