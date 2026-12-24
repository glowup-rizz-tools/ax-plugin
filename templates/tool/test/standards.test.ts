// 표준 점검기(scripts/check-standards.mjs)를 임시 폴더에 실행해 통과·실패 사례를 확인한다.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

type Files = Record<string, string | null>;
const CHECKER = path.resolve(import.meta.dirname, '../scripts/check-standards.mjs');
const PKG = { packageManager: 'pnpm@12.30.1', engines: { node: '>=26 <27' }, devEngines: { runtime: { name: 'node', version: '>=26 <27', onFail: 'error' } }, scripts: { typecheck: 'tsc', lint: 'node x', test: 'node --test', start: 'node x' }, dependencies: { pg: '8.23.1', express: '5.3.0', typescript: '7.1.2' } };
const SCREEN_PKG = { ...PKG, devDependencies: { react: '19.3.1', 'react-router': '8.5.5', vite: '8.4.5', '@tanstack/react-query': '5.108.9' } };

// 화면이 없는 도구의 최소 모양
const SERVER_BASE: Files = {
  'README.md': '# x\n', OWNERS: 'owner: a@b.com\n', 'CHANGELOG.md': '- x\n', '.env.example': 'PORT=3000\n',
  'docs/ARCHITECTURE.md': '# a\n', 'docs/RUNBOOK.md': '# r\n', 'pnpm-lock.yaml': "lockfileVersion: '9.0'\n", 'pnpm-workspace.yaml': 'allowBuilds: {}\n',
  'ax-tool.json': JSON.stringify({ tool_id: 'ax-demo', owner: 'a@b.com', dept: 'dev', purpose: '시험', data_classes: [], external_connections: [], stack: { node: '26' } }),
  Dockerfile: 'FROM node:26-alpine AS build\nWORKDIR /app\nFROM node:26-alpine\nUSER node\nCMD ["node", "x.js"]\n',
  'tsconfig.json': JSON.stringify({ compilerOptions: { strict: true } }),
  'package.json': JSON.stringify(PKG),
  'server/config.ts': 'export const port = 3000;\n',
  'server/domain/x.ts': 'export type X = { id: string };\n',
  'server/services/s.ts': "import type { X } from '../domain/x.ts';\nexport const s = (x: X) => x;\n",
  'server/http/handler.ts': "import { s } from '../services/s.ts';\nexport const h = s;\n",
  'server/app.ts': 'export const composition = 1;\n',
  'test/a.test.ts': 'export {};\n',
};

// 화면이 있는 도구 = 위 모양 + 화면 파일들
const SCREEN_BASE: Files = {
  ...SERVER_BASE,
  'package.json': JSON.stringify(SCREEN_PKG),
  'web/index.html': '<div id="root"></div>\n',
  'web/shared/api/index.ts': 'export async function getJson(u: string) { return (await fetch(u)).json(); }\n',
  'web/shared/config/index.ts': "export const base = import.meta.env.VITE_BASE ?? '';\n",
  'web/entities/memo/index.ts': "export type { Memo } from './model/types.ts';\nexport { MemoList } from './ui/MemoList.tsx';\n",
  'web/entities/memo/model/types.ts': 'export type Memo = { id: string; text: string };\n',
  'web/entities/memo/api/list.ts': "import { getJson } from '@/shared/api';\nexport const listMemos = () => getJson('/api/memos');\n",
  'web/entities/memo/ui/MemoList.tsx': "import { listMemos } from '../api/list.ts';\nexport const MemoList = () => listMemos;\n",
  'web/features/add-memo/index.ts': "export { AddMemo } from './ui/AddMemo.tsx';\n",
  'web/features/add-memo/ui/AddMemo.tsx': "import { MemoList } from '@/entities/memo';\nexport const AddMemo = () => MemoList;\n",
  'web/pages/home/index.ts': "export { HomePage } from './ui/HomePage.tsx';\n",
  'web/pages/home/ui/HomePage.tsx': "import { AddMemo } from '@/features/add-memo';\nimport { MemoList } from '@/entities/memo';\nexport const HomePage = () => [AddMemo, MemoList];\n",
  'web/app/App.tsx': "import { HomePage } from '@/pages/home';\nexport const App = HomePage;\n",
};

function run(base: Files, change: Files = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ax-std-'));
  try {
    for (const [rel, text] of Object.entries({ ...base, ...change })) {
      if (text === null) continue;
      fs.mkdirSync(path.dirname(path.join(dir, rel)), { recursive: true });
      fs.writeFileSync(path.join(dir, rel), text);
    }
    const env = { ...process.env };
    delete env.GITHUB_REPOSITORY;
    const r = spawnSync(process.execPath, [CHECKER, dir], { encoding: 'utf8', env });
    return { code: r.status, out: `${r.stdout}${r.stderr}` };
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
}
function expectFail(rule: string, change: Files, pattern: RegExp, base = SCREEN_BASE) {
  const r = run(base, change);
  assert.equal(r.code, 1, `실패해야 하는데 통과했습니다: ${JSON.stringify(change)}`);
  const line = r.out.split('\n').find((l) => l.includes(`[${rule}]`) && pattern.test(l));
  assert.ok(line, `${rule} ${pattern} 가 없습니다: ${r.out}`);
}
function expectPass(base: Files, change: Files = {}) {
  const r = run(base, change);
  assert.equal(r.code, 0, r.out);
  return r.out;
}

test('올바른 도구는 통과한다. 화면이 없으면 R9 를 건너뛴다', () => {
  assert.doesNotMatch(expectPass(SERVER_BASE), /R9/);
  assert.match(expectPass(SCREEN_BASE), /R1~R8, R9, R10/);
});

test('R4: 표준 기술이 빠지거나 다른 기술이 섞이거나 버전을 고정하지 않으면 실패한다', () => {
  const pkg = (dependencies: object) => ({ 'package.json': JSON.stringify({ ...SCREEN_PKG, dependencies }) });
  expectFail('R4', pkg({ typescript: '7.1.2' }), /빠졌습니다: express/);
  expectFail('R4', { 'package.json': JSON.stringify(PKG) }, /빠졌습니다: vite/);
  expectFail('R4', pkg({ ...PKG.dependencies, next: '16.5.1' }), /표준 기술이 아닌 패키지입니다: next/);
  expectFail('R4', pkg({ ...PKG.dependencies, express: '^5.3.0' }), /정확히 고정/);
});

test('R4: TypeScript 는 7 이상만 통과한다', () => {
  const pkg = (typescript: string) => ({ 'package.json': JSON.stringify({ ...SCREEN_PKG, dependencies: { ...PKG.dependencies, typescript } }) });
  for (const v of ['5.9.3', '6.0.2']) expectFail('R4', pkg(v), /typescript 는 7 이상/);
  for (const v of ['7.0.2', '10.0.0']) expectPass(SCREEN_BASE, pkg(v));
});

test('R4: tsconfig.json 을 읽지 못하면 이유를 알린다', () => {
  expectFail('R4', { 'tsconfig.json': '// 주석\n{ "compilerOptions": { "strict": true } }' }, /tsconfig\.json 을 읽지 못했습니다/);
});

test('R4: Node.js 는 26 만 통과한다', () => {
  const pkg = (change: object) => ({ 'package.json': JSON.stringify({ ...SCREEN_PKG, ...change }) });
  for (const node of [undefined, '>=22.22', '>=24 <25', '>=26', '>=26 <28', '26 || 27']) expectFail('R4', pkg({ engines: { node } }), /engines\.node/);
  for (const runtime of [undefined, { ...PKG.devEngines.runtime, version: '>=22' }, { ...PKG.devEngines.runtime, onFail: 'warn' }]) expectFail('R4', pkg({ devEngines: { runtime } }), /devEngines\.runtime/);
  for (const v of ['22', '24', '25', '27', '260']) expectFail('R5', { Dockerfile: `FROM node:${v}-alpine\nUSER node\n` }, /node:26/);
  expectFail('R5', { Dockerfile: 'FROM node:26-alpine AS build\nFROM node:22-alpine\nUSER node\n' }, /node:26/);
  for (const v of ['26', '26-alpine', '26.15.1-alpine']) expectPass(SCREEN_BASE, { Dockerfile: `FROM node:${v}\nUSER node\n` });
});

test('패키지 관리는 pnpm 12 만 통과한다', () => {
  const pkg = (packageManager?: string) => ({ 'package.json': JSON.stringify({ ...SCREEN_PKG, packageManager }) });
  for (const v of [undefined, 'npm@11.0.0', 'pnpm@11.5.1', 'pnpm@13.0.0', 'pnpm@120.0.0', 'pnpm@latest', 'pnpm@12']) expectFail('R4', pkg(v), /packageManager/);
  for (const v of ['pnpm@12.30.1', 'pnpm@12.31.0', 'pnpm@12.30.1+sha512.ab12']) expectPass(SCREEN_BASE, pkg(v));
  for (const f of ['pnpm-lock.yaml', 'pnpm-workspace.yaml']) expectFail('R1', { [f]: null }, new RegExp(`없습니다: ${f}`));
  for (const f of ['package-lock.json', 'yarn.lock']) expectFail('R1', { [f]: '{}\n' }, /pnpm 을 씁니다/);
  const image = (line: string) => ({ Dockerfile: `FROM node:26-alpine\n${line}\nUSER node\n` });
  for (const line of ['COPY package.json package-lock.json ./', 'RUN npm ci', 'RUN npm install', 'RUN npm i --omit=dev', 'RUN yarn install']) expectFail('R5', image(line), /표준 틀의 Dockerfile/);
  expectPass(SCREEN_BASE, image('# npm ci 를 쓰지 않는다\nRUN npm install -g pnpm@12.30.1\nRUN pnpm install --frozen-lockfile'));
});

test('R5: Dockerfile 의 다단계 빌드는 허용하고 latest 는 막는다', () => {
  expectFail('R5', { Dockerfile: 'FROM node:latest\nUSER node\n' }, /node:26/);
});

test('R6: 계층을 거꾸로 가져오거나 DB·express·환경 변수·외부 호출을 다른 계층에서 쓰면 실패한다', () => {
  for (const [file, text, msg] of [
    ['server/domain/x.ts', "import { s } from '../services/s.ts';\nexport type X = typeof s;\n", /domain 계층이 services/],
    ['server/http/handler.ts', "import { r } from '../repositories/r.ts';\nexport const h = r;\n", /http 계층이 repositories/],
    ['server/services/s.ts', "import pg from 'pg';\nexport const s = pg;\n", /라이브러리\(pg\)/],
    ['server/services/s.ts', "import type { Request } from 'express';\nexport const s = (r: Request) => r;\n", /express 는/],
    ['server/services/s.ts', 'export const s = process.env.KEY;\n', /server\/config\.ts/],
    ['server/services/s.ts', "export const s = () => fetch('https://x');\n", /외부 호출/],
    ['server/misc/x.ts', 'export {};\n', /허용된 계층이 아닙니다/],
    ['src/x.ts', 'export {};\n', /src 폴더를 쓰지 않습니다/],
  ] as [string, string, RegExp][]) expectFail('R6', { [file]: text }, msg, SERVER_BASE);
});

test('화면과 서버는 서로의 코드를 가져올 수 없다', () => {
  expectFail('R9', { 'web/entities/memo/model/types.ts': "export type { X as Memo } from '../../../../server/domain/x.ts';\n" }, /web\/ 안에서만/);
  expectFail('R6', { 'server/services/s.ts': "import { base } from '../../web/shared/config/index.ts';\nexport const s = base;\n" }, /server\/ 안에서만/);
});

test('R9: 아래 층이 위 층을 가져오면 실패한다(별칭과 상대 경로 모두)', () => {
  expectFail('R9', { 'web/entities/memo/ui/MemoList.tsx': "import { HomePage } from '@/pages/home';\nexport const MemoList = HomePage;\n" }, /entities → pages/);
  expectFail('R9', { 'web/entities/memo/ui/MemoList.tsx': "import { HomePage } from '../../../pages/home/index.ts';\nexport const MemoList = HomePage;\n" }, /entities → pages/);
  expectFail('R9', { 'web/pages/home/ui/HomePage.tsx': "import { App } from '@/app/App';\nexport const HomePage = App;\n" }, /pages → app/);
});

test('R9: 같은 층의 다른 조각이나 다른 조각의 안쪽 파일을 가져오면 실패한다', () => {
  expectFail('R9', { 'web/features/other/index.ts': 'export const other = 1;\n', 'web/features/add-memo/ui/AddMemo.tsx': "import { other } from '@/features/other';\nexport const AddMemo = other;\n" }, /같은 층의 다른 조각/);
  expectFail('R9', { 'web/pages/home/ui/HomePage.tsx': "import { MemoList } from '@/entities/memo/ui/MemoList.tsx';\nexport const HomePage = MemoList;\n" }, /조각 안쪽 파일을 직접/);
  expectPass(SCREEN_BASE, { 'web/pages/home/ui/HomePage.tsx': "import { MemoList } from '@/entities/memo/index.ts';\nexport const HomePage = MemoList;\n" });
});

test('R9: 폴더 구조를 점검한다', () => {
  expectFail('R9', { 'web/features/add-memo/index.ts': null }, /공개 창구 index\.ts 가 없습니다/);
  expectFail('R9', { 'web/features/loose.ts': 'export {};\n' }, /바로 아래에는 파일을 두지 않습니다/);
  expectFail('R9', { 'web/components/Button.tsx': 'export {};\n' }, /허용된 폴더가 아닙니다/);
});

test('R9: 서버 호출은 api 구역에서만, 환경 변수는 VITE_ 만 shared/config 에서만 쓴다', () => {
  expectFail('R9', { 'web/entities/memo/ui/MemoList.tsx': "export const MemoList = () => fetch('/api/memos');\n" }, /서버 호출/);
  expectPass(SCREEN_BASE, { 'web/features/add-memo/api/save.ts': "export const save = () => fetch('/api/memos', { method: 'POST' });\n" });
  expectPass(SCREEN_BASE, { 'web/shared/config/index.ts': 'export const prod = import.meta.env?.PROD ?? false;\n' });
  for (const env of ['process.env.KEY', 'import.meta.env.KEY', 'import.meta.env?.KEY', 'import.meta.env']) expectFail('R9', { 'web/shared/config/index.ts': `export const k = ${env};\n` }, /비밀값 금지/);
  expectFail('R9', { 'web/entities/memo/api/list.ts': 'export const k = import.meta.env.VITE_BASE;\n' }, /shared\/config 에서만/);
});

test('R9: 주석 속 언급과 테스트 파일은 무시한다', () => {
  expectPass(SCREEN_BASE, {
    'web/entities/memo/ui/MemoList.tsx': "// fetch('/x') 와 process.env.SECRET 은 여기서 쓰지 않는다\n/* axios 도 마찬가지 */\nexport const MemoList = 1;\n",
    'web/entities/memo/ui/MemoList.test.tsx': "import { HomePage } from '@/pages/home';\nexport const t = HomePage;\n",
  });
});

const ID = 'id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY';
const sql = (...files: string[]): Files => Object.fromEntries(files.map((s, i) => [`db/migrations/00${i + 1}_step.sql`, s]));

test('R10: DB 구조 위반을 막고, 주석·문자열 속 단어와 올바른 SQL 은 통과한다', () => {
  expectPass(SERVER_BASE, sql(`-- team REFERENCES 는 주석\nCREATE TABLE memo (${ID}, amount bigint, note varchar(20) DEFAULT 'real', created_at timestamptz, updated_at timestamp with time zone);\n`));
  for (const [cols, pattern] of [
    ['b_no bigint REFERENCES b(id)', /외래 키/],
    ['at timestamp', /timestamptz/],
    ['price double precision', /근사값/],
  ] as [string, RegExp][]) expectFail('R10', sql(`CREATE TABLE a (${ID}, ${cols});`), pattern, SERVER_BASE);
  expectFail('R10', sql("CREATE TYPE s AS ENUM ('a');"), /ENUM/, SERVER_BASE);
  expectFail('R10', { 'db/migrations/Init.sql': 'SELECT 1;' }, /파일 이름/, SERVER_BASE);
});

test('R10: 모든 표의 id 는 bigint 순번이어야 한다', () => {
  for (const col of ['id uuid PRIMARY KEY', 'id bigserial PRIMARY KEY', 'id int GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY', 'id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY', 'id bigint PRIMARY KEY', 'name text'])
    expectFail('R10', sql(`CREATE TABLE a (${col});`), /id 는 "id bigint/, SERVER_BASE);
});

test('R10: 논리 FK 는 bigint 이고 관계 주석과 인덱스가 있어야 통과한다', () => {
  const NOTE = '-- 관계: item.shop_id -> shop.id (논리 FK)\n-- 의미: 지금 있어야 하는 참조\n-- 삭제 정책: 막는다\n';
  const TABLES = `CREATE TABLE shop (${ID});\nCREATE TABLE item (${ID}, shop_id bigint NOT NULL, amount numeric(10, 2), erp_product_id varchar(40));\n`;
  const INDEX = 'CREATE INDEX ix_item_shop_id ON item (shop_id);\n';
  expectPass(SERVER_BASE, sql(NOTE + TABLES + INDEX));
  expectPass(SERVER_BASE, sql(TABLES, NOTE + INDEX));
  expectPass(SERVER_BASE, sql(NOTE + TABLES.replace('numeric(10, 2)', 'numeric(10, 2), UNIQUE (shop_id, amount)')));
  const fail = (text: string, pattern: RegExp) => expectFail('R10', sql(text), pattern, SERVER_BASE);
  fail(NOTE + TABLES.replace('shop_id bigint', 'shop_id uuid') + INDEX, /bigint 여야 합니다.*item\.shop_id/);
  fail(TABLES + INDEX, /논리 FK 주석.*item\.shop_id/);
  fail(NOTE.replace(/-- 삭제.*\n/, '') + TABLES + INDEX, /논리 FK 주석/);
  fail(NOTE + TABLES, /인덱스가 없습니다.*item\.shop_id/);
  fail(`CREATE TABLE shop (${ID});\nCREATE TABLE item (${ID});\nALTER TABLE item ADD COLUMN shop_id bigint;`, /item\.shop_id/);
});
