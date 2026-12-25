// 개발팀 표준 점검: 인계 가능한 구조·기술 스택·계층 경계를 자동으로 확인한다. 위반이 있으면 종료 코드 1(고친 뒤 배포한다).
// 규칙 문서: ax-plugin 저장소 standards/ (01 기술 스택, 02 계층 경계, 03 인계 가능 구조, 04 화면 구조, 05 DB 구조)
import fs from 'node:fs';
import path from 'node:path';

const root = process.argv[2] ? path.resolve(process.argv[2]) : process.cwd();
const violations = [];
const bad = (rule, msg, where = '') => violations.push(`[${rule}] ${msg}${where ? `  (${where})` : ''}`);
const read = (p) => fs.readFileSync(path.join(root, p), 'utf8');
const exists = (p) => fs.existsSync(path.join(root, p));
const isScreen = exists('web');

// R1 필수 파일(인계 가능 구조)
for (const f of ['README.md', 'OWNERS', 'ax-tool.json', 'CHANGELOG.md', '.env.example', 'Dockerfile', 'tsconfig.json', 'docs/ARCHITECTURE.md', 'docs/RUNBOOK.md', 'pnpm-lock.yaml', 'pnpm-workspace.yaml'])
  if (!exists(f)) bad('R1', `필수 파일이 없습니다: ${f}`);
for (const f of ['package-lock.json', 'yarn.lock'])
  if (exists(f)) bad('R1', `패키지 관리는 pnpm 을 씁니다. pnpm-lock.yaml 만 남기고 지우세요: ${f}`);

// 전환하던 도구는 기능 표(docs/ARCHITECTURE.md)의 상태가 "남음"인 줄을 모두 옮겨야 끝난다. "원본 폴더:"가 적힌 문서는 다른 말로 적은 상태도 남은 것으로 본다
if (exists('docs/ARCHITECTURE.md')) {
  const doc = read('docs/ARCHITECTURE.md');
  const converting = /원본 폴더\s*:/.test(doc.replaceAll('*', ''));
  const left = [];
  let found = false;
  let col = 0;
  for (const line of doc.split('\n')) {
    const c = line.split(/(?<!\\)\|/).map((x) => x.replace(/[*_`~]/g, '').replace(/^[^\p{L}\p{N}]+/u, '').trim());
    if (c.length < 3) col = 0;
    else if (c.includes('기능') && c.includes('상태')) { col = c.indexOf('상태'); found = true; }
    else if (col && !/^[\s|:-]+$/.test(line) && (/남음\s*([(),]|$)/.test(c[col] ?? '') || (converting && !/^(옮김|확인함|보류)/.test(c[col] ?? '')))) left.push(c);
  }
  if (converting && !/실제 자료\s*:[ \t]*\S/.test(doc.replaceAll('*', ''))) bad('R1', '실제 자료를 옮겼는지 적으세요. "실제 자료: 안 옮김(이유)", "실제 자료: <날짜> 옮김(건수)", "실제 자료: 없음" 가운데 하나입니다', 'docs/ARCHITECTURE.md');
  if (converting && !found) bad('R1', '옮길 기능 표가 없습니다. "기능"과 "상태" 칸이 있는 표로 적으세요', 'docs/ARCHITECTURE.md');
  if (left.length) bad('R1', `아직 옮기지 않은 기능이 ${left.length}개 있습니다: ${left.slice(0, 5).map((c) => c.filter(Boolean)[0]).join(', ')}`, 'docs/ARCHITECTURE.md');
}

// R2 도구 메타데이터
let meta = null;
if (exists('ax-tool.json')) {
  try { meta = JSON.parse(read('ax-tool.json')); } catch { bad('R2', 'ax-tool.json이 올바른 JSON이 아닙니다'); }
}
// 틀의 자리 표시("TODO: 부서 이름")만 찾는다. "Todo 관리" 같은 도구의 이름과 설명은 막지 않는다
const isTodo = (v) => typeof v === 'string' ? /^\s*TODO\s*(:|$)/i.test(v) : v !== null && typeof v === 'object' && Object.values(v).some(isTodo);
if (meta) {
  for (const k of ['tool_id', 'owner', 'dept', 'purpose', 'data_classes', 'external_connections', 'stack'])
    if (meta[k] === undefined || meta[k] === '' || isTodo(meta[k])) bad('R2', `ax-tool.json의 ${k}를 채워 주세요(TODO 금지)`);
  if (meta.tool_id && !/^ax-[a-z0-9-]{2,40}$/.test(meta.tool_id)) bad('R2', 'tool_id 형식 오류');
  const repoName = (process.env.GITHUB_REPOSITORY ?? '').split('/')[1];
  if (repoName && meta.tool_id && meta.tool_id !== repoName) bad('R2', `tool_id(${meta.tool_id})가 레포 이름(${repoName})과 다릅니다. 템플릿을 복사한 뒤 고치지 않은 것 같습니다`);
  if (meta.data_classes && !Array.isArray(meta.data_classes)) bad('R2', 'data_classes는 배열이어야 합니다');
}

// R3 담당자
if (exists('OWNERS')) {
  const owners = read('OWNERS').split('\n').filter((l) => /^owner\s*:\s*\S/i.test(l) && !isTodo(l.replace(/^owner\s*:/i, '')));
  if (owners.length === 0) bad('R3', 'OWNERS에 "owner: <이름/이메일>" 줄이 한 개 이상 필요합니다(담당자 없는 도구는 운영할 수 없습니다)');
}

// R4 기술 스택(패키지·런타임)
const OTHER_STACK = /^(next|nuxt|vue|svelte|@sveltejs\/kit|@angular\/core|jquery|react-scripts|fastify|koa|@nestjs\/core|axios|swr|redux|@reduxjs\/toolkit|formik|mysql2?|mongodb|mongoose|sqlite3|better-sqlite3|firebase|firebase-admin|@supabase\/supabase-js|prisma|@prisma\/client|typeorm|sequelize|moment|request)$/;
if (exists('package.json')) {
  const pkg = JSON.parse(read('package.json'));
  const NODE = '>=26 <27', runtime = pkg.devEngines?.runtime;
  if (pkg.engines?.node !== NODE) bad('R4', `package.json 의 engines.node 는 "${NODE}" 이어야 합니다`);
  if (runtime?.version !== NODE || runtime?.onFail !== 'error') bad('R4', 'package.json 의 devEngines.runtime 은 표준 틀과 같아야 합니다(다른 버전의 Node.js 로 설치하지 못하게 막습니다)');
  if (!/^pnpm@12\.\d+\.\d+(\+|$)/.test(pkg.packageManager ?? '')) bad('R4', 'package.json 의 packageManager 는 pnpm@12.30.1 처럼 pnpm 12 의 정확한 버전이어야 합니다');
  for (const s of ['typecheck', 'lint', 'test', 'start']) if (!pkg.scripts?.[s]) bad('R4', `package.json scripts.${s}가 필요합니다`);
  const all = { ...pkg.dependencies, ...pkg.devDependencies };
  for (const [name, ver] of Object.entries(all))
    if (!/^\d+\.\d+\.\d+$/.test(ver)) bad('R4', `${name} 버전은 정확히 고정해야 합니다(^ ~ * latest git 금지): ${ver}`);
  for (const name of ['express', 'typescript', ...(isScreen ? ['react', 'react-router', 'vite', '@tanstack/react-query'] : [])])
    if (!all[name]) bad('R4', `표준 기술이 빠졌습니다: ${name}`);
  if (parseInt(all.typescript, 10) < 7) bad('R4', `typescript 는 7 이상이어야 합니다: ${all.typescript}`);
  for (const name of Object.keys(all)) if (OTHER_STACK.test(name)) bad('R4', `표준 기술이 아닌 패키지입니다: ${name} (표준 1에서 같은 역할의 기술을 쓰세요)`);
}
if (exists('tsconfig.json')) {
  let ts = null;
  try { ts = JSON.parse(read('tsconfig.json')); } catch { bad('R4', 'tsconfig.json 을 읽지 못했습니다. 주석과 끝 쉼표를 지우세요'); }
  if (ts && ts.compilerOptions?.strict !== true) bad('R4', 'tsconfig strict가 켜져 있어야 합니다');
}

// R5 컨테이너
if (exists('Dockerfile')) {
  const d = read('Dockerfile');
  // 다단계 빌드의 단계 이름(FROM node:26-alpine AS build)은 허용한다. 모든 FROM 줄이 node:26 계열이어야 한다.
  const froms = d.split('\n').filter((l) => /^FROM\s/i.test(l));
  if (froms.length === 0 || !froms.every((l) => /^FROM\s+node:26(\.\d+)*(-[a-z0-9.]+)?(\s+AS\s+\w+)?\s*$/i.test(l.trim()))) bad('R5', 'Dockerfile 기반 이미지는 node:26 계열(latest 금지)이어야 합니다');
  if (!/^USER\s+(?!root\b)\S+/m.test(d)) bad('R5', 'Dockerfile에 비루트 USER가 필요합니다');
  if (/\bnpm (ci|clean-install|i|install)\b(?!\s+(-g|--global)\b)|\byarn\b|package-lock\.json/.test(d.replace(/^\s*#.*$/gm, ''))) bad('R5', 'Dockerfile 이 pnpm 이 아닌 것으로 설치합니다. 표준 틀의 Dockerfile 로 바꾸세요');
  if (/^ADD\s+https?:/m.test(d)) bad('R5', 'Dockerfile에서 원격 ADD 금지');
}

// 소스 읽기 도우미
const CODE_FILE = /\.(ts|tsx|js|jsx|mjs)$/;
const TEST_FILE = /\.test\.[a-z]+$/;
function walk(dir, skip = () => false) {
  return fs.readdirSync(dir, { withFileTypes: true }).filter((e) => !skip(e.name)).flatMap((e) => (e.isDirectory() ? walk(path.join(dir, e.name), skip) : [path.join(dir, e.name)]));
}
const stripComments = (t) => t.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' ')).replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1');
function importsOf(text) {
  const out = [];
  for (const m of text.matchAll(/(?:^|[^\w$.])(?:import|export)\s+(?:type\s+)?(?:[^'";]*?\s+from\s+)?['"]([^'"]+)['"]/g)) out.push({ spec: m[1], index: m.index });
  for (const m of text.matchAll(/\bimport\(\s*['"]([^'"]+)['"]\s*\)/g)) out.push({ spec: m[1], index: m.index });
  return out;
}
// 폴더 안 코드 파일을 읽는다. 가져오기의 target 은 저장소 기준 경로 조각이고, 외부 패키지면 null 이다. @/ 는 web/ 이다.
function sources(base) {
  return walk(path.join(root, base)).filter((f) => CODE_FILE.test(f) && !TEST_FILE.test(f)).map((file) => {
    const rel = path.relative(root, file).split(path.sep).join('/');
    const text = stripComments(fs.readFileSync(file, 'utf8'));
    const where = (i) => `${rel}:${text.slice(0, i).split('\n').length}`;
    const imports = importsOf(text).map(({ spec, index }) => {
      const abs = spec.startsWith('@/') ? path.join(root, 'web', spec.slice(2)) : spec.startsWith('.') ? path.resolve(path.dirname(file), spec) : null;
      return { spec, at: where(index), target: abs && path.relative(root, abs).replace(CODE_FILE, '').split(path.sep) };
    });
    return { rel, parts: rel.split('/').slice(1), text, where, imports };
  });
}
const API_CALL = /\bfetch\s*\(|\bXMLHttpRequest\b|\baxios\b/;
const SERVER_ENV = /process\.env/;

// R4, R9 예전 코드를 그대로 끼워 넣지 않는다. 옛 HTML 을 iframe 으로 보여 주는 것은 전환이 아니다
const OLD_SCREEN = '옛 화면을 그대로 넣지 않습니다. React 화면(pages, features, entities)으로 만드세요. 인쇄는 window.print()와 인쇄용 CSS 로, 글자 강조는 React 요소로 합니다';
const HTML_TEXT = /<!doctype html|<html[\s>]/i;
const RAW_HTML = /<!doctype html|<html[\s>]|\bsrcDoc\b|\bdangerouslySetInnerHTML\b|\binnerHTML\s*=(?!=|\s*(?:''|""|``))|\binsertAdjacentHTML\b/i;
const WORKER = /^web\/public\/([\w.-]+\/)*(sw|[\w.-]*worker[\w.-]*)\.m?js$/i; // PDF 뷰어 같은 라이브러리의 작업 파일
const relative = (f) => path.relative(root, f).split(path.sep).join('/');
const oldScreens = [];
for (const rel of walk(root, (name) => name.startsWith('.') || ['node_modules', 'venv', '__pycache__'].includes(name)).map(relative)) {
  if (/^(dist|docs|tests?|coverage|build|playwright-report|server\/adapters)\/.*\.html?$/i.test(rel) || WORKER.test(rel)) continue;
  if ((/\.html?$/i.test(rel) && rel !== 'web/index.html') || (rel.startsWith('web/public/') && CODE_FILE.test(rel))) oldScreens.push(rel);
  else if (/^(server|web)\/.*\.(js|jsx|mjs|cjs)$/.test(rel)) bad('R4', '서버와 화면 코드는 TypeScript(.ts, .tsx)로 씁니다', rel);
}
if (exists('web/index.html') && /<script/i.test(read('web/index.html').replace(/<!--[\s\S]*?-->|<script\b[^>]*\bsrc=["']\.?\/app\/[^"']+["'][^>]*>\s*<\/script>/gi, '')))
  bad('R9', 'web/index.html 에는 /app/ 의 시작 파일을 부르는 script 만 둡니다. 화면은 React 로 옮기세요');
for (const base of ['server', 'web'].filter(exists)) for (const { rel, text, where } of sources(base)) {
  if (rel.startsWith('web/public/')) continue;
  const old = base === 'web' ? text.search(RAW_HTML) : rel.startsWith('server/adapters/') ? -1 : text.search(HTML_TEXT); // adapters 는 메일 본문을 만든다
  if (old >= 0) oldScreens.push(where(old));
  if (read(rel).includes('@ts-nocheck')) bad('R4', '@ts-nocheck 로 타입 검사를 끄지 않습니다', rel);
}

if (oldScreens.length) bad('R9', OLD_SCREEN, oldScreens.slice(0, 3).join(', ') + (oldScreens.length > 3 ? ` 외 ${oldScreens.length - 3}개` : ''));

// R6 서버 계층 경계: http → services → repositories·adapters → domain. 설정(config)만 환경 변수를 읽는다.
const LAYERS = {
  http: ['services', 'domain', 'config'],
  services: ['repositories', 'adapters', 'domain', 'config'],
  repositories: ['domain', 'config'],
  adapters: ['domain', 'config'],
  domain: [],
};
const DB_LIBS = /^(pg|@electric-sql|postgres|redis|ioredis|knex|kysely|drizzle-orm|@aws-sdk)(\/|$)/;
function checkServer() {
  for (const { rel, parts, text, where, imports } of sources('server')) {
    const layer = parts[0];
    const known = layer in LAYERS;
    if (!known && !['config.ts', 'app.ts', 'main.ts'].includes(parts.join('/'))) bad('R6', `server 바로 아래 허용된 계층이 아닙니다: ${rel} (${Object.keys(LAYERS).join(', ')})`);
    for (const { spec, at, target } of imports) {
      if (target) {
        const to = target[1];
        if (target[0] !== 'server') bad('R6', `서버 코드는 server/ 안에서만 가져올 수 있습니다(${spec})`, at);
        else if (known && to !== layer && !LAYERS[layer].includes(to)) bad('R6', `계층 위반: ${layer} 계층이 ${to}을(를) 가져올 수 없습니다`, at);
      } else if (DB_LIBS.test(spec) && !['repositories', 'adapters'].includes(layer)) {
        bad('R6', `데이터·외부 서비스 라이브러리(${spec})는 repositories/adapters 계층에서만 쓸 수 있습니다`, at);
      } else if (/^express(\/|$)/.test(spec) && known && layer !== 'http') bad('R6', 'express 는 http 계층과 app.ts 에서만 쓸 수 있습니다', at);
    }
    if (SERVER_ENV.test(text) && rel !== 'server/config.ts') bad('R6', '환경 변수는 server/config.ts에서만 읽을 수 있습니다', where(text.search(SERVER_ENV)));
    if (API_CALL.test(text) && !['adapters', 'repositories'].includes(layer)) bad('R6', '외부 호출(fetch 등)은 adapters/repositories 계층에서만 할 수 있습니다', where(text.search(API_CALL)));
  }
}
if (exists('server')) checkServer();
else bad('R1', 'server 폴더가 없습니다');
if (exists('src')) bad('R6', 'src 폴더를 쓰지 않습니다. 서버 코드는 server/, 화면 코드는 web/ 에 두세요');

// R9 화면 구조: 화면(web/)이 있는 도구만. 규칙 문서 standards/04-frontend.md
// 층 의존 방향(위→아래), 같은 층 다른 조각 금지, 조각은 index 로만 가져오기, 서버 호출은 api 구역, 비밀값 금지.
const FE_RANK = { shared: 0, entities: 1, features: 2, widgets: 3, pages: 4, app: 5 }; // 큰 수에서 작은 수로만 가져올 수 있다
const SLICED = ['pages', 'widgets', 'features', 'entities'];                            // 조각(slice) 폴더를 두는 층. app 과 shared 는 조각이 없다
const FE_ENV_BAD = /process\.env|import\.meta\.env(?!\??\.(?:VITE_[A-Z0-9_]+|DEV|PROD|MODE)\b)/g;
function checkScreen() {
  for (const e of fs.readdirSync(path.join(root, 'web'), { withFileTypes: true })) {
    const ok = e.isDirectory() ? e.name in FE_RANK || e.name === 'public' : !CODE_FILE.test(e.name);
    if (!ok) bad('R9', `web 바로 아래 허용된 폴더가 아닙니다: web/${e.name} (${Object.keys(FE_RANK).join(', ')})`);
  }
  for (const layer of SLICED.filter((l) => exists(`web/${l}`))) {
    for (const e of fs.readdirSync(path.join(root, 'web', layer), { withFileTypes: true })) {
      if (!e.isDirectory()) bad('R9', `web/${layer} 바로 아래에는 파일을 두지 않습니다. 조각 폴더(예: web/${layer}/memo/)를 만들고 그 안에 두세요`, `web/${layer}/${e.name}`);
      else if (!exists(`web/${layer}/${e.name}/index.ts`)) bad('R9', '조각의 공개 창구 index.ts 가 없습니다. 다른 곳은 이 파일로만 가져옵니다', `web/${layer}/${e.name}`);
    }
  }
  for (const { rel, parts, text, where, imports } of sources('web')) {
    const [layer, slice] = parts;
    if (!(layer in FE_RANK)) continue;
    for (const { spec, at, target } of imports) {
      if (!target) continue;
      const [base, tLayer, tSlice, ...inner] = target;
      if (base !== 'web') { bad('R9', `화면 코드는 web/ 안에서만 가져올 수 있습니다(${spec}). 서버와는 API 로만 주고받습니다`, at); continue; }
      if (!(tLayer in FE_RANK)) continue;
      if (FE_RANK[tLayer] > FE_RANK[layer]) { bad('R9', `위 층을 가져올 수 없습니다: ${layer} → ${tLayer}. 가져오는 방향은 app → pages → widgets → features → entities → shared(위에서 아래)뿐입니다`, at); continue; }
      if (!SLICED.includes(tLayer)) continue;
      if (!tSlice) bad('R9', `${tLayer} 는 조각 이름까지 적어 가져오세요(예: @/${tLayer}/이름)`, at);
      else if (tLayer === layer && tSlice === slice) continue;
      else if (tLayer === layer) bad('R9', `같은 층의 다른 조각을 가져올 수 없습니다: ${layer}/${slice} → ${tLayer}/${tSlice}. 공통으로 쓸 것은 아래 층(entities, shared)으로 내리세요`, at);
      else if (inner.length > 0 && inner.join('/') !== 'index') bad('R9', `조각 안쪽 파일을 직접 가져올 수 없습니다(${spec}). @/${tLayer}/${tSlice} (index.ts)로 가져오세요`, at);
    }
    if (API_CALL.test(text) && parts[layer === 'shared' ? 1 : 2] !== 'api') bad('R9', '서버 호출(fetch 등)은 api 구역(shared/api 또는 <층>/<조각>/api)에서만 할 수 있습니다', where(text.search(API_CALL)));
    for (const m of text.matchAll(FE_ENV_BAD)) bad('R9', '화면 코드는 VITE_ 로 시작하는 환경 변수만 읽을 수 있습니다(비밀값 금지)', where(m.index));
    if (/import\.meta\.env/.test(text) && !rel.startsWith('web/shared/config/')) bad('R9', '화면의 환경 변수는 web/shared/config 에서만 읽을 수 있습니다', where(text.search(/import\.meta\.env/)));
  }
}
if (isScreen) checkScreen();

// R10 DB 구조: 표준 5(standards/05-database.md) 중 SQL 에서 바로 찾을 수 있는 규칙만 본다.
const migDir = path.join(root, 'db', 'migrations');
if (exists('db/migrations')) {
  const RULES = [
    [/\bREFERENCES\b|\bFOREIGN\s+KEY\b/gi, '물리 외래 키를 만들지 않습니다(논리 FK). 관계의 의미와 삭제 정책을 주석으로 적고 인덱스를 두세요'],
    [/\btimestamp\b(?!\s*(?:\(\d\)\s*)?with\s+time\s+zone)/gi, '시간대 없는 timestamp 를 쓰지 않습니다. timestamptz 를 쓰세요'],
    [/\bdouble\s+precision\b|\bfloat[48]?\b|\breal\b|\bmoney\b/gi, '금액·수량에 근사값 타입을 쓰지 않습니다. bigint 나 numeric 을 쓰세요'],
    [/\bAS\s+ENUM\b/gi, 'DB 전용 ENUM 을 쓰지 않습니다. varchar 와 CHECK 를 쓰세요'],
  ];
  for (const f of fs.readdirSync(migDir).filter((x) => x.endsWith('.sql')).sort()) {
    // 주석과 문자열 안의 단어는 보지 않는다(줄 번호는 유지)
    const sql = fs.readFileSync(path.join(migDir, f), 'utf8').replace(/\/\*[\s\S]*?\*\/|--[^\n]*|'(?:[^']|'')*'/g, (m) => m.replace(/[^\n]/g, ' '));
    if (!/^\d{3}_[a-z0-9_]+\.sql$/.test(f)) bad('R10', '파일 이름은 NNN_설명.sql(영문 소문자·숫자·밑줄)이어야 합니다', `db/migrations/${f}`);
    for (const [re, msg] of RULES) for (const m of sql.matchAll(re)) bad('R10', msg, `db/migrations/${f}:${sql.slice(0, m.index).split('\n').length}`);
  }
  checkTables();
}

// ID 와 논리 FK: 모든 표의 id 는 bigint 순번이다. `<표>_id` 컬럼이 이 도구의 표를 가리키면 같은 bigint 이고,
// 관계 주석(의미·삭제 정책)과 그 컬럼으로 시작하는 인덱스가 있어야 한다. 주석과 인덱스는 뒤 번호 파일에 있어도 된다(이미 적용한 파일을 고치지 않게).
// 공통 컬럼을 빼면 이름과 값만 남는 표, 또는 이름 컬럼이 둘 이상인데 수량, 금액, 날짜 컬럼이 없는 표. 종류(type, kind)와 글자만 있는 공지 같은 표는 업무 표로 본다
function isGrabBag(parts) {
  const own = parts.map((x) => x.trim()).filter((x) => x && !/^(id|(created|updated|deleted)_(at|by)|legacy_id|request_key|CONSTRAINT|PRIMARY|UNIQUE|CHECK|EXCLUDE)\b/i.test(x));
  const names = own.filter((x) => /^(key|collection(_name)?|namespace|store_name|(record|store|storage|item|data|doc)_key)\s/i.test(x));
  const kinds = own.filter((x) => /^(kind|type|\w+_type)\s/i.test(x));
  const values = own.filter((x) => /^\w*(content|value|data|payload|body|document|state|attributes)\s+(text|varchar|jsonb?)\b/i.test(x));
  const json = values.some((x) => /^\w+\s+jsonb?\b/i.test(x));
  const business = own.some((x) => /^\w+\s+(bigint|int|integer|smallint|numeric|decimal|date)\b/i.test(x) && !/^(revision|version)\s/i.test(x));
  if (!values.length) return false;
  return (names.length > 1 && !business) || (names.length + kinds.length + values.length === own.length && (names.length > 0 || (kinds.length > 0 && json)));
}

function checkTables() {
  const raw = fs.readdirSync(migDir).filter((x) => x.endsWith('.sql')).sort().map((f) => fs.readFileSync(path.join(migDir, f), 'utf8')).join('\n');
  const sql = raw.replace(/\/\*[\s\S]*?\*\/|--[^\n]*|'(?:[^']|'')*'/g, ' ').replaceAll('"', '');
  const drops = [...sql.matchAll(/\bDROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?([^;]+)/gi)].map((d) => ({ index: d.index, names: d[1].toLowerCase().split(',').map((x) => x.trim().split(/\s/)[0].split('.').pop()) }));
  const tables = new Set();
  const cols = [];
  const indexed = new Set();
  const add = (table, col) => indexed.add(`${table}.${col}`.toLowerCase());
  for (const m of sql.matchAll(/\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:\w+\.)?(\w+)\s*\(/gi)) {
    const table = m[1].toLowerCase();
    if (drops.some((d) => d.index > m.index && d.names.includes(table))) continue;
    tables.add(table);
    const parts = [''];
    for (let i = m.index + m[0].length, depth = 1; i < sql.length && depth > 0; i += 1) {
      if (sql[i] === '(') depth += 1;
      if (sql[i] === ')') depth -= 1;
      if (depth === 1 && sql[i] === ',') parts.push('');
      else if (depth > 0) parts[parts.length - 1] += sql[i];
    }
    if (isGrabBag(parts) && !/(setting|config|preference|template|event|log)s?$/.test(table))
      bad('R10', '여러 종류의 자료를 이름과 값으로만 담는 표를 만들지 않습니다. 업무 대상별 표로 나누세요', table);
    if (!parts.some((x) => /^\s*id\s+bigint\b/i.test(x) && /\bGENERATED\s+BY\s+DEFAULT\s+AS\s+IDENTITY\b/i.test(x) && /\bPRIMARY\s+KEY\b/i.test(x)))
      bad('R10', 'id 는 "id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY" 로 만드세요(uuid·int·serial 금지)', table);
    for (const part of parts) {
      const key = part.match(/\b(?:PRIMARY\s+KEY|UNIQUE)\s*\(\s*(\w+)/i);
      if (key) add(table, key[1]);
      const col = part.trim().match(/^(\w+)_id\s+(\w+)/i);
      if (!col) continue;
      cols.push([table, col[1].toLowerCase(), col[2].toLowerCase()]);
      if (/\bUNIQUE\b|\bPRIMARY\s+KEY\b/i.test(part)) add(table, `${col[1]}_id`);
    }
  }
  for (const m of sql.matchAll(/\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:\w+\.)?(\w+)([^;]*)/gi)) {
    for (const c of m[2].matchAll(/\bADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(\w+)_id\s+(\w+)/gi)) cols.push([m[1].toLowerCase(), c[1].toLowerCase(), c[2].toLowerCase()]);
    for (const c of m[2].matchAll(/\b(?:PRIMARY\s+KEY|UNIQUE)\s*\(\s*(\w+)/gi)) add(m[1], c[1]);
  }
  for (const m of sql.matchAll(/\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+[^;]*?\bON\s+(?:\w+\.)?(\w+)\s*(?:USING\s+\w+\s*)?\(\s*(\w+)/gi)) add(m[1], m[2]);
  for (const [table, ref, type] of cols) {
    if (!tables.has(ref)) continue;
    const at = `${table}.${ref}_id`;
    if (type !== 'bigint') bad('R10', `관계 컬럼은 가리키는 표의 id 와 같은 bigint 여야 합니다(지금 ${type})`, at);
    const note = raw.match(new RegExp(`--[^\\n]*\\b${table}\\.${ref}_id\\s*->\\s*${ref}\\.\\w+[^\\n]*(?:\\n[ \\t]*--[^\\n]*)*`, 'i'))?.[0] ?? '';
    if (!note.includes('의미:') || !note.includes('삭제 정책:')) bad('R10', `논리 FK 주석이 없습니다. "-- 관계: ${at} -> ${ref}.id (논리 FK)" 아래에 "-- 의미:"와 "-- 삭제 정책:"을 적으세요`, at);
    if (!indexed.has(at)) bad('R10', '논리 FK 컬럼으로 시작하는 인덱스가 없습니다', at);
  }
}

// R7 테스트
const testDir = path.join(root, 'test');
const testFiles = fs.existsSync(testDir) ? walk(testDir).filter((f) => TEST_FILE.test(f)) : [];
if (!testFiles.length) bad('R7', '테스트 파일(test/*.test.ts)이 한 개 이상 필요합니다');
else {
  const tests = testFiles.filter((f) => !/^(standards|gate)\.test\.ts$/.test(path.basename(f))).map((f) => fs.readFileSync(f, 'utf8')).join('\n');
  const pages = exists('web/pages') ? fs.readdirSync(path.join(root, 'web/pages'), { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name) : [];
  for (const page of pages) if (!new RegExp(`pages/${page}['"/]`).test(tests)) bad('R7', '화면 시험이 없습니다. test/ 에서 이 화면을 그려 불러오는 중, 없음, 실패를 확인하세요', `web/pages/${page}`);
  const apis = exists('server/app.ts') ? [...read('server/app.ts').matchAll(/\bapi\.use\(\s*['"`](\/[^'"`]+)/g)].map((m) => m[1]) : [];
  for (const api of apis) if (!tests.includes(api)) bad('R7', 'API 시험이 없습니다. test/ 에서 서버를 띄워 이 주소를 불러 보세요', api);
}

// R8 비밀값 흔적(최소 검사: 실제 검사는 gitleaks가 한다)
if (exists('.env')) bad('R8', '환경 변수 실파일(.env)은 레포에 두지 않습니다(.env.example만)');

if (violations.length) {
  console.error(`표준 위반 ${violations.length}건:\n` + violations.map((v) => ' - ' + v).join('\n'));
  process.exit(1);
}
console.log(`표준 점검 통과(R1~R8${isScreen ? ', R9' : ''}, R10)`);
