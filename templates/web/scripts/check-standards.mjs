// 개발팀 표준 점검: 인계 가능한 구조·기술 스택·계층 경계를 자동으로 확인한다. 위반이 있으면 종료 코드 1(고친 뒤 배포한다).
// 규칙 문서: ax-plugin 저장소 standards/ (01 기술 스택, 02 계층 경계, 03 인계 가능 구조, 04 화면 구조, 05 DB 구조)
import fs from 'node:fs';
import path from 'node:path';

const root = process.argv[2] ? path.resolve(process.argv[2]) : process.cwd();
const violations = [];
const bad = (rule, msg, where = '') => violations.push(`[${rule}] ${msg}${where ? `  (${where})` : ''}`);
const read = (p) => fs.readFileSync(path.join(root, p), 'utf8');
const exists = (p) => fs.existsSync(path.join(root, p));

// R1 필수 파일(인계 가능 구조)
for (const f of ['README.md', 'OWNERS', 'ax-tool.json', 'CHANGELOG.md', '.env.example', 'Dockerfile', 'tsconfig.json', 'docs/ARCHITECTURE.md', 'docs/RUNBOOK.md', 'package-lock.json'])
  if (!exists(f)) bad('R1', `필수 파일이 없습니다: ${f}`);

// R2 도구 메타데이터
let meta = null;
if (exists('ax-tool.json')) {
  try { meta = JSON.parse(read('ax-tool.json')); } catch { bad('R2', 'ax-tool.json이 올바른 JSON이 아닙니다'); }
}
if (meta) {
  for (const k of ['tool_id', 'owner', 'dept', 'purpose', 'data_classes', 'external_connections', 'stack'])
    if (meta[k] === undefined || meta[k] === '' || /TODO/i.test(JSON.stringify(meta[k]))) bad('R2', `ax-tool.json의 ${k}를 채워 주세요(TODO 금지)`);
  if (meta.tool_id && !/^ax-[a-z0-9-]{2,40}$/.test(meta.tool_id)) bad('R2', 'tool_id 형식 오류');
  const repoName = (process.env.GITHUB_REPOSITORY ?? '').split('/')[1];
  if (repoName && meta.tool_id && meta.tool_id !== repoName) bad('R2', `tool_id(${meta.tool_id})가 레포 이름(${repoName})과 다릅니다. 템플릿을 복사한 뒤 고치지 않은 것 같습니다`);
  if (meta.data_classes && !Array.isArray(meta.data_classes)) bad('R2', 'data_classes는 배열이어야 합니다');
}

// R3 담당자
if (exists('OWNERS')) {
  const owners = read('OWNERS').split('\n').filter((l) => /^owner\s*:/i.test(l) && !/TODO/i.test(l) && l.split(':')[1].trim());
  if (owners.length === 0) bad('R3', 'OWNERS에 "owner: <이름/이메일>" 줄이 한 개 이상 필요합니다(담당자 없는 도구는 운영할 수 없습니다)');
}

// R4 기술 스택(패키지·런타임)
if (exists('package.json')) {
  const pkg = JSON.parse(read('package.json'));
  if (!/>=\s*22/.test(pkg.engines?.node ?? '')) bad('R4', 'engines.node는 지원 중인 LTS(>=22)로 지정해야 합니다');
  for (const s of ['typecheck', 'lint', 'test', 'start']) if (!pkg.scripts?.[s]) bad('R4', `package.json scripts.${s}가 필요합니다`);
  const all = { ...pkg.dependencies, ...pkg.devDependencies };
  for (const [name, ver] of Object.entries(all))
    if (!/^\d+\.\d+\.\d+$/.test(ver)) bad('R4', `${name} 버전은 정확히 고정해야 합니다(^ ~ * latest git 금지): ${ver}`);
  for (const name of Object.keys(all)) if (['moment', 'request', 'left-pad'].includes(name)) bad('R4', `사용 금지 패키지: ${name}`);
}
if (exists('tsconfig.json')) {
  const ts = JSON.parse(read('tsconfig.json')).compilerOptions ?? {};
  if (ts.strict !== true) bad('R4', 'tsconfig strict가 켜져 있어야 합니다');
}

// R5 컨테이너
if (exists('Dockerfile')) {
  const d = read('Dockerfile');
  // 다단계 빌드의 단계 이름(FROM node:22-alpine AS build)은 허용한다. 모든 FROM 줄이 node:22 계열이어야 한다.
  const froms = d.split('\n').filter((l) => /^FROM\s/i.test(l));
  if (froms.length === 0 || !froms.every((l) => /^FROM\s+node:22(\.\d+)*(-[a-z0-9.]+)?(\s+AS\s+\w+)?\s*$/i.test(l.trim()))) bad('R5', 'Dockerfile 기반 이미지는 node:22 계열(latest 금지)이어야 합니다');
  if (!/^USER\s+(?!root\b)\S+/m.test(d)) bad('R5', 'Dockerfile에 비루트 USER가 필요합니다');
  if (/^ADD\s+https?:/m.test(d)) bad('R5', 'Dockerfile에서 원격 ADD 금지');
}

// R6 계층 경계: ui → services → repositories → domain. 설정(config)만 환경 변수를 읽는다.
const LAYERS = {
  ui: ['services', 'domain', 'config'],
  services: ['repositories', 'domain', 'config', 'adapters'],
  repositories: ['domain', 'config'],
  adapters: ['domain', 'config'],
  domain: [],
};
const DB_LIBS = /^(pg|mysql2?|mongodb|redis|ioredis|@aws-sdk\/|knex|prisma|@prisma\/|typeorm|sequelize)/;
function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)]));
}
const src = path.join(root, 'src');
// 화면(프론트엔드) 도구: 루트에 app/ 이 있거나 src 아래 화면 층 폴더가 하나라도 있으면 R9 를 점검한다.
const FE_RANK = { shared: 0, entities: 1, features: 2, widgets: 3, views: 4 };   // 위(큰 수)에서 아래(작은 수)로만 가져올 수 있다
const FE_LAYERS = Object.keys(FE_RANK);
const SLICED = ['views', 'widgets', 'features', 'entities'];                      // 조각(slice) 폴더를 두는 층. shared 는 구역(segment)만 둔다
const isScreen = fs.existsSync(path.join(root, 'app')) || FE_LAYERS.some((l) => fs.existsSync(path.join(src, l)));
if (fs.existsSync(src)) {
  for (const file of walk(src).filter((f) => /\.(ts|tsx|js|mjs)$/.test(f))) {
    const rel = path.relative(src, file);
    const layer = rel.split(path.sep)[0];
    const text = fs.readFileSync(file, 'utf8');
    const where = (i) => `src/${rel}:${text.slice(0, i).split('\n').length}`;
    const isRootFile = ['config.ts', 'app.ts', 'server.ts'].includes(rel);
    if (isScreen && FE_LAYERS.includes(layer)) continue;   // 화면 층은 R9 가 점검한다(환경 변수·fetch 규칙이 서버 코드와 다르다)
    if (!isRootFile && !LAYERS[layer]) {
      if (isScreen) bad('R9', `src 바로 아래 허용된 폴더가 아닙니다: ${rel} (화면 층: views, widgets, features, entities, shared / 서버 층: ui, services, repositories, adapters, domain)`);
      else bad('R6', `src 바로 아래 허용된 계층이 아닙니다: ${rel} (ui, services, repositories, adapters, domain)`);
    }
    for (const m of text.matchAll(/(?:from|import)\s+['"]([^'"]+)['"]/g)) {
      const spec = m[1];
      if (spec.startsWith('node:')) continue;
      if (spec.startsWith('.')) {
        const target = path.relative(src, path.resolve(path.dirname(file), spec));
        const tl = target.split(path.sep)[0].replace(/\.(ts|js|mjs)$/, '');
        if (LAYERS[layer] && tl !== layer && !LAYERS[layer].includes(tl))
          bad('R6', `계층 위반: ${layer} 계층이 ${tl}을(를) 가져올 수 없습니다`, where(m.index));
      } else if (DB_LIBS.test(spec) && !['repositories', 'adapters'].includes(layer)) {
        bad('R6', `데이터·외부 서비스 라이브러리(${spec})는 repositories/adapters 계층에서만 쓸 수 있습니다`, where(m.index));
      }
    }
    if (/process\.env/.test(text) && rel !== 'config.ts') bad('R6', 'process.env는 src/config.ts에서만 읽을 수 있습니다', `src/${rel}`);
    if (/\bfetch\(|XMLHttpRequest|axios/.test(text) && !['adapters', 'repositories'].includes(layer)) bad('R6', '외부 호출(fetch 등)은 adapters/repositories 계층에서만 할 수 있습니다', `src/${rel}`);
  }
} else bad('R1', 'src 폴더가 없습니다');

// R9 화면(프론트엔드) 구조: 화면이 있는 도구만. 규칙 문서 standards/04-frontend.md
// 층 의존 방향(위→아래), 같은 층 다른 조각 금지, 조각은 index 로만 가져오기, 서버 호출은 api 구역, app/ 은 얇게, 비밀값 금지.
const APP_MAX_LINES = 30;   // app/ 파일 하나에 둘 수 있는 코드 줄 수(빈 줄·주석 제외). 라우트 연결 정도만 허용한다.
const CODE_FILE = /\.(ts|tsx|js|jsx|mjs)$/;
const stripComments = (t) => t.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' ')).replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1');
const lineOf = (text, i) => text.slice(0, i).split('\n').length;
const importsOf = (text) => {
  const out = [];
  for (const m of text.matchAll(/(?:^|[^\w$.])(?:import|export)\s+(?:type\s+)?(?:[^'";]*?\s+from\s+)?['"]([^'"]+)['"]/g)) out.push({ spec: m[1], index: m.index });
  for (const m of text.matchAll(/\bimport\(\s*['"]([^'"]+)['"]\s*\)/g)) out.push({ spec: m[1], index: m.index });
  return out;
};
// 가져오기 문자열을 파일 경로로 푼다. 외부 패키지는 null. 상대 경로와 @/ (= src/) 별칭을 모두 해석한다.
const resolveSpec = (file, spec) => (spec.startsWith('@/') ? path.join(src, spec.slice(2)) : spec.startsWith('.') ? path.resolve(path.dirname(file), spec) : null);
const stripExt = (n) => n.replace(/\.(ts|tsx|js|jsx|mjs)$/, '');
const API_CALL = /\bfetch\s*\(|\bXMLHttpRequest\b|\baxios\b/;
const ENV_ANY = /process\.env/;
const ENV_NOT_PUBLIC = /process\.env(?!\.NEXT_PUBLIC_[A-Z0-9_]+)/g;

function checkScreen() {
  // 층 폴더 구조: 조각 폴더 + index 공개 창구
  for (const layer of SLICED) {
    const dir = path.join(src, layer);
    if (!fs.existsSync(dir)) continue;
    for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
      if (!e.isDirectory()) { bad('R9', `src/${layer} 바로 아래에는 파일을 두지 않습니다. 조각 폴더(예: src/${layer}/memo/)를 만들고 그 안에 두세요`, `src/${layer}/${e.name}`); continue; }
      const hasIndex = ['index.ts', 'index.tsx', 'index.js', 'index.mjs'].some((f) => fs.existsSync(path.join(dir, e.name, f)));
      if (!hasIndex) bad('R9', '조각의 공개 창구 index.ts 가 없습니다. 다른 곳은 이 파일로만 가져옵니다', `src/${layer}/${e.name}`);
    }
  }
  // src 화면 코드
  for (const layer of FE_LAYERS) {
    const dir = path.join(src, layer);
    if (!fs.existsSync(dir)) continue;
    for (const file of walk(dir).filter((f) => CODE_FILE.test(f) && !/\.test\.[a-z]+$/.test(f))) {
      const rel = path.relative(src, file);
      const parts = rel.split(path.sep);
      const srcSlice = parts[1];
      const text = stripComments(fs.readFileSync(file, 'utf8'));
      const where = (i) => `src/${rel}:${lineOf(text, i)}`;
      for (const { spec, index } of importsOf(text)) {
        const target = resolveSpec(file, spec);
        if (!target) continue;
        const tRel = path.relative(src, target);
        if (tRel.startsWith('..')) { bad('R9', `src 밖 파일(${spec})을 가져올 수 없습니다`, where(index)); continue; }
        const tParts = stripExt(tRel).split(path.sep);
        const tLayer = tParts[0];
        if (!FE_LAYERS.includes(tLayer)) continue;   // 서버 코드 가져오기는 표준 2(R6)와 화면 규칙 밖
        if (FE_RANK[tLayer] > FE_RANK[layer]) { bad('R9', `위 층을 가져올 수 없습니다: ${layer} → ${tLayer}. 가져오는 방향은 views → widgets → features → entities → shared(위에서 아래)뿐입니다`, where(index)); continue; }
        if (tLayer === 'shared') continue;           // shared 는 조각 없이 구역(api, config, ui, lib)만 있다
        const tSlice = tParts[1];
        if (!tSlice) { bad('R9', `${tLayer} 는 조각 이름까지 적어 가져오세요(예: @/${tLayer}/이름)`, where(index)); continue; }
        if (tLayer === layer && tSlice === srcSlice) continue;                      // 같은 조각 안
        if (tLayer === layer) { bad('R9', `같은 층의 다른 조각을 가져올 수 없습니다: ${layer}/${srcSlice} → ${tLayer}/${tSlice}. 공통으로 쓸 것은 아래 층(entities, shared)으로 내리세요`, where(index)); continue; }
        const inner = tParts.slice(2);
        if (inner.length > 0 && !(inner.length === 1 && inner[0] === 'index')) bad('R9', `조각 안쪽 파일을 직접 가져올 수 없습니다(${spec}). @/${tLayer}/${tSlice} (index.ts)로 가져오세요`, where(index));
      }
      if (API_CALL.test(text)) {
        const inApi = layer === 'shared' ? parts[1] === 'api' : parts[2] === 'api';
        if (!inApi) bad('R9', '서버 호출(fetch, axios 등)은 api 구역(shared/api 또는 <층>/<조각>/api)에서만 할 수 있습니다', where(text.search(API_CALL)));
      }
      for (const m of text.matchAll(ENV_NOT_PUBLIC)) bad('R9', '화면 코드는 NEXT_PUBLIC_ 로 시작하는 환경 변수만 읽을 수 있습니다(비밀값 금지)', where(m.index));
      if (ENV_ANY.test(text) && !(layer === 'shared' && parts[1] === 'config')) bad('R9', '환경 변수는 src/shared/config 에서만 읽을 수 있습니다', `src/${rel}`);
    }
  }
  // app/ (Next.js 라우팅): 얇게. 화면은 src/views 에서 가져와 내보내기만 한다. 서버 라우트(route.ts)는 src/ui 를 연결만 한다.
  const appDir = path.join(root, 'app');
  if (fs.existsSync(appDir)) {
    for (const file of walk(appDir).filter((f) => CODE_FILE.test(f))) {
      const rel = path.relative(root, file);
      const isRoute = /(^|[\\/])route\.(ts|js|mjs)$/.test(rel);
      const text = stripComments(fs.readFileSync(file, 'utf8'));
      const where = (i) => `${rel}:${lineOf(text, i)}`;
      const lines = text.split('\n').filter((l) => l.trim()).length;
      if (lines > APP_MAX_LINES) bad('R9', `app/ 파일은 ${APP_MAX_LINES}줄 이하여야 합니다(${lines}줄). 내용은 src/views(화면) 또는 src/ui(서버 응답)로 옮기고 여기서는 연결만 하세요`, rel);
      for (const { spec, index } of importsOf(text)) {
        if (/\.(css|scss)$/.test(spec)) continue;
        const target = resolveSpec(file, spec);
        if (target === null && spec.startsWith('.')) continue;
        if (target === null) {
          if (!/^(next|react)(\/|$)/.test(spec)) bad('R9', `app/ 에서는 next, react 와 src/views 만 가져올 수 있습니다(${spec})`, where(index));
          continue;
        }
        const tParts = stripExt(path.relative(src, target)).split(path.sep);
        if (isRoute && (tParts[0] === 'ui' || (tParts.length === 1 && tParts[0] === 'app'))) continue;   // 서버 라우트: src/ui 와 조립(src/app.ts)만
        if (!isRoute && tParts[0] === 'views' && tParts[1] && (tParts.length === 2 || (tParts.length === 3 && tParts[2] === 'index'))) continue;
        bad('R9', isRoute ? `서버 라우트에서는 src/ui 와 src/app.ts 만 가져올 수 있습니다(${spec})` : `app/ 에서는 src/views 의 조각만 가져올 수 있습니다(${spec}). 예: @/views/home`, where(index));
      }
      if (API_CALL.test(text)) bad('R9', 'app/ 에서 서버 호출(fetch, axios 등)을 하지 않습니다. api 구역으로 옮기세요', rel);
      if (ENV_ANY.test(text)) bad('R9', 'app/ 에서 환경 변수를 읽지 않습니다. 비밀값은 서버 코드(src/config.ts)에서만 읽습니다', rel);
    }
  }
}
if (isScreen) checkScreen();

// R10 DB 구조: 표준 5(standards/05-database.md) 중 SQL 에서 바로 찾을 수 있는 규칙만 본다.
const migDir = path.join(root, 'db', 'migrations');
if (exists('db/migrations')) {
  const RULES = [
    [/\bREFERENCES\b|\bFOREIGN\s+KEY\b/gi, '물리 외래 키를 만들지 않습니다(논리 FK). 관계의 의미와 삭제 정책을 주석으로 적고 인덱스를 두세요'],
    [/\b(?:small|big)?serial\b|\bGENERATED\s+(?:ALWAYS|BY\s+DEFAULT)\s+AS\s+IDENTITY\b|\bAUTO_INCREMENT\b/gi, '순번 ID를 쓰지 않습니다. uuid 를 쓰세요'],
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
  checkRelations();
}

// 논리 FK: `<표>_id` 컬럼이 이 도구의 표를 가리키면 관계 주석(의미·삭제 정책)과 그 컬럼으로 시작하는 인덱스가 있어야 한다.
// 주석과 인덱스는 뒤 번호 파일에 있어도 된다(이미 적용한 파일을 고치지 않게).
function checkRelations() {
  const raw = fs.readdirSync(migDir).filter((x) => x.endsWith('.sql')).sort().map((f) => fs.readFileSync(path.join(migDir, f), 'utf8')).join('\n');
  const sql = raw.replace(/\/\*[\s\S]*?\*\/|--[^\n]*|'(?:[^']|'')*'/g, ' ').replaceAll('"', '');
  const tables = new Set();
  const cols = [];
  const indexed = new Set();
  const add = (table, col) => indexed.add(`${table}.${col}`.toLowerCase());
  for (const m of sql.matchAll(/\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:\w+\.)?(\w+)\s*\(/gi)) {
    const table = m[1].toLowerCase();
    tables.add(table);
    const parts = [''];
    for (let i = m.index + m[0].length, depth = 1; i < sql.length && depth > 0; i += 1) {
      if (sql[i] === '(') depth += 1;
      if (sql[i] === ')') depth -= 1;
      if (depth === 1 && sql[i] === ',') parts.push('');
      else if (depth > 0) parts[parts.length - 1] += sql[i];
    }
    for (const part of parts) {
      const key = part.match(/\b(?:PRIMARY\s+KEY|UNIQUE)\s*\(\s*(\w+)/i);
      if (key) add(table, key[1]);
      const col = part.trim().match(/^(\w+)_id\s+\w+/i);
      if (!col) continue;
      cols.push([table, col[1].toLowerCase()]);
      if (/\bUNIQUE\b|\bPRIMARY\s+KEY\b/i.test(part)) add(table, `${col[1]}_id`);
    }
  }
  for (const m of sql.matchAll(/\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:\w+\.)?(\w+)([^;]*)/gi)) {
    for (const c of m[2].matchAll(/\bADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(\w+)_id\s+\w+/gi)) cols.push([m[1].toLowerCase(), c[1].toLowerCase()]);
    for (const c of m[2].matchAll(/\b(?:PRIMARY\s+KEY|UNIQUE)\s*\(\s*(\w+)/gi)) add(m[1], c[1]);
  }
  for (const m of sql.matchAll(/\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+[^;]*?\bON\s+(?:\w+\.)?(\w+)\s*(?:USING\s+\w+\s*)?\(\s*(\w+)/gi)) add(m[1], m[2]);
  for (const [table, ref] of cols) {
    if (!tables.has(ref)) continue;
    const at = `${table}.${ref}_id`;
    const note = raw.match(new RegExp(`--[^\\n]*\\b${table}\\.${ref}_id\\s*->\\s*${ref}\\.\\w+[^\\n]*(?:\\n[ \\t]*--[^\\n]*)*`, 'i'))?.[0] ?? '';
    if (!note.includes('의미:') || !note.includes('삭제 정책:')) bad('R10', `논리 FK 주석이 없습니다. "-- 관계: ${at} -> ${ref}.id (논리 FK)" 아래에 "-- 의미:"와 "-- 삭제 정책:"을 적으세요`, at);
    if (!indexed.has(at)) bad('R10', '논리 FK 컬럼으로 시작하는 인덱스가 없습니다', at);
  }
}

// R7 테스트
const testDir = path.join(root, 'test');
if (!fs.existsSync(testDir) || walk(testDir).filter((f) => /\.test\.(ts|js|mjs)$/.test(f)).length === 0) bad('R7', '테스트 파일(test/*.test.ts)이 한 개 이상 필요합니다');

// R8 비밀값 흔적(최소 검사: 실제 검사는 gitleaks가 한다)
if (exists('.env')) bad('R8', '환경 변수 실파일(.env)은 레포에 두지 않습니다(.env.example만)');

if (violations.length) {
  console.error(`표준 위반 ${violations.length}건:\n` + violations.map((v) => ' - ' + v).join('\n'));
  process.exit(1);
}
console.log(`표준 점검 통과(R1~R8${isScreen ? ', R9' : ''}, R10)`);
