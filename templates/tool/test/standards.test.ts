// 표준 점검기(scripts/check-standards.mjs)를 임시 프로젝트 폴더에 실행해 통과·실패 사례를 확인한다.
// 서버 전용 도구는 R1~R8, 화면이 있는 도구는 R1~R9 를 점검한다(규칙 문서: standards/04-frontend.md).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

const CHECKER = path.resolve(import.meta.dirname, '../scripts/check-standards.mjs');

// 서버 전용 도구의 최소 모양(R1~R8 통과)
const SERVER_BASE: Record<string, string> = {
  'README.md': '# x\n', OWNERS: 'owner: a@b.com\n', 'CHANGELOG.md': '- x\n', '.env.example': 'PORT=3000\n',
  'docs/ARCHITECTURE.md': '# a\n', 'docs/RUNBOOK.md': '# r\n', 'package-lock.json': '{}\n',
  'ax-tool.json': JSON.stringify({ tool_id: 'ax-demo', owner: 'a@b.com', dept: 'dev', purpose: '시험', data_classes: [], external_connections: [], stack: { node: '22' } }),
  Dockerfile: 'FROM node:22-alpine AS build\nWORKDIR /app\nFROM node:22-alpine\nUSER node\nCMD ["node", "x.js"]\n',
  'tsconfig.json': JSON.stringify({ compilerOptions: { strict: true } }),
  'package.json': JSON.stringify({ engines: { node: '>=22.18' }, scripts: { typecheck: 'tsc', lint: 'node x', test: 'node --test', start: 'node x' }, dependencies: { pg: '8.23.1' } }),
  'src/config.ts': 'export const port = 3000;\n',
  'src/domain/x.ts': 'export type X = { id: number };\n',
  'src/services/s.ts': "import type { X } from '../domain/x.ts';\nexport const s = (x: X) => x;\n",
  'src/ui/handler.ts': "import { s } from '../services/s.ts';\nexport const h = s;\n",
  'src/app.ts': "export const composition = 1;\n",
  'test/a.test.ts': 'export {};\n',
};

// 화면이 있는 도구(R9 통과) = 서버 전용 도구 + 화면 파일들
const SCREEN_BASE: Record<string, string> = {
  ...SERVER_BASE,
  'src/shared/api/index.ts': 'export async function getJson(u: string) { return (await fetch(u)).json(); }\n',
  'src/shared/config/index.ts': "export const base = process.env.NEXT_PUBLIC_BASE ?? '';\n",
  'src/entities/memo/index.ts': "export type { Memo } from './model/types.ts';\nexport { MemoList } from './ui/MemoList.tsx';\n",
  'src/entities/memo/model/types.ts': 'export type Memo = { id: number; text: string };\n',
  'src/entities/memo/api/list.ts': "import { getJson } from '@/shared/api';\nexport const listMemos = () => getJson('/api/memos');\n",
  'src/entities/memo/ui/MemoList.tsx': "import { listMemos } from '../api/list.ts';\nexport const MemoList = () => listMemos;\n",
  'src/features/add-memo/index.ts': "export { AddMemo } from './ui/AddMemo.tsx';\n",
  'src/features/add-memo/ui/AddMemo.tsx': "import { MemoList } from '@/entities/memo';\nexport const AddMemo = () => MemoList;\n",
  'src/views/home/index.ts': "export { HomePage } from './ui/HomePage.tsx';\n",
  'src/views/home/ui/HomePage.tsx': "import { AddMemo } from '@/features/add-memo';\nimport { MemoList } from '@/entities/memo';\nexport const HomePage = () => [AddMemo, MemoList];\n",
  'app/page.tsx': "import { HomePage } from '@/views/home';\nexport default function Page() { return HomePage; }\n",
  'app/api/memos/route.ts': "import { h } from '@/ui/handler';\nimport { composition } from '@/app';\nexport const GET = () => [h, composition];\n",
};

function run(base: Record<string, string>, change: Record<string, string | null> = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ax-std-'));
  try {
    const files: Record<string, string | null> = { ...base, ...change };
    for (const [rel, text] of Object.entries(files)) {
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

function expectFail(change: Record<string, string | null>, pattern: RegExp, rule = 'R9') {
  const r = run(SCREEN_BASE, change);
  assert.equal(r.code, 1, `실패해야 하는데 통과했습니다: ${r.out}`);
  assert.match(r.out, new RegExp(`\\[${rule}\\]`));
  assert.match(r.out, pattern);
}

test('서버 전용 도구는 R9 를 건너뛰고 통과한다', () => {
  const r = run(SERVER_BASE);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /R1~R8/);
});

test('서버 전용 도구에서 알 수 없는 src 폴더는 기존처럼 R6 로 막힌다', () => {
  const r = run(SERVER_BASE, { 'src/misc/x.ts': 'export {};\n' });
  assert.equal(r.code, 1);
  assert.match(r.out, /\[R6\].*허용된 계층/);
});

test('Dockerfile 의 다단계 빌드(AS 이름)는 허용하고, latest 는 막는다', () => {
  assert.equal(run(SERVER_BASE).code, 0);
  const r = run(SERVER_BASE, { Dockerfile: 'FROM node:latest\nUSER node\n' });
  assert.equal(r.code, 1);
  assert.match(r.out, /\[R5\]/);
});

test('올바른 구조의 화면 도구는 R1~R10 으로 통과한다', () => {
  const r = run(SCREEN_BASE);
  assert.equal(r.code, 0, r.out);
  assert.match(r.out, /R1~R8, R9, R10/);
});

test('R9: 아래 층이 위 층을 가져오면 실패한다(별칭과 상대 경로 모두)', () => {
  expectFail({ 'src/entities/memo/ui/MemoList.tsx': "import { HomePage } from '@/views/home';\nexport const MemoList = HomePage;\n" }, /위 층을 가져올 수 없습니다: entities → views/);
  expectFail({ 'src/entities/memo/ui/MemoList.tsx': "import { HomePage } from '../../../views/home/index.ts';\nexport const MemoList = HomePage;\n" }, /위 층을 가져올 수 없습니다/);
  expectFail({ 'src/shared/api/index.ts': "import { Memo } from '@/entities/memo';\nexport const x = fetch('/a'); export type M = Memo;\n" }, /위 층을 가져올 수 없습니다: shared → entities/);
});

test('R9: 같은 층의 다른 조각을 가져오면 실패한다', () => {
  expectFail({
    'src/features/other/index.ts': "export const other = 1;\n",
    'src/features/add-memo/ui/AddMemo.tsx': "import { other } from '@/features/other';\nexport const AddMemo = other;\n",
  }, /같은 층의 다른 조각/);
});

test('R9: 다른 조각의 안쪽 파일을 직접 가져오면 실패하고, index 로 가져오는 것은 통과한다', () => {
  expectFail({ 'src/views/home/ui/HomePage.tsx': "import { MemoList } from '@/entities/memo/ui/MemoList.tsx';\nexport const HomePage = MemoList;\n" }, /조각 안쪽 파일을 직접/);
  const ok = run(SCREEN_BASE, { 'src/views/home/ui/HomePage.tsx': "import { MemoList } from '@/entities/memo/index.ts';\nexport const HomePage = MemoList;\n" });
  assert.equal(ok.code, 0, ok.out);
});

test('R9: 조각 폴더 구조(index 창구, 층 바로 아래 파일)를 점검한다', () => {
  expectFail({ 'src/features/add-memo/index.ts': null }, /공개 창구 index\.ts 가 없습니다/);
  expectFail({ 'src/features/loose.ts': 'export {};\n' }, /바로 아래에는 파일을 두지 않습니다/);
});

test('R9: fetch·axios 는 api 구역에서만 쓸 수 있다', () => {
  expectFail({ 'src/entities/memo/ui/MemoList.tsx': "export const MemoList = () => fetch('/api/memos');\n" }, /서버 호출/);
  expectFail({ 'src/views/home/ui/HomePage.tsx': "import axios from 'axios';\nexport const HomePage = axios;\n" }, /서버 호출/);
  const ok = run(SCREEN_BASE, { 'src/features/add-memo/api/save.ts': "export const save = () => fetch('/api/memos', { method: 'POST' });\n" });
  assert.equal(ok.code, 0, ok.out);
});

test('R9: app/ 은 얇아야 한다(줄 수, 가져오기 범위, 서버 호출·환경 변수 금지)', () => {
  const long = Array.from({ length: 40 }, (_, i) => `const a${i} = ${i};`).join('\n');
  expectFail({ 'app/page.tsx': `import { HomePage } from '@/views/home';\n${long}\nexport default function Page() { return HomePage; }\n` }, /30줄 이하/);
  expectFail({ 'app/page.tsx': "import { AddMemo } from '@/features/add-memo';\nexport default function Page() { return AddMemo; }\n" }, /src\/views 의 조각만/);
  expectFail({ 'app/page.tsx': "import _ from 'lodash';\nexport default function Page() { return _; }\n" }, /next, react 와 src\/views/);
  expectFail({ 'app/page.tsx': "import { HomePage } from '@/views/home';\nexport default function Page() { fetch('/x'); return HomePage; }\n" }, /app\/ 에서 서버 호출/);
  expectFail({ 'app/page.tsx': "import { HomePage } from '@/views/home';\nexport default function Page() { return process.env.X ?? HomePage; }\n" }, /app\/ 에서 환경 변수/);
});

test('R9: 서버 라우트는 src/ui 와 src/app.ts 만 연결할 수 있다', () => {
  expectFail({ 'app/api/memos/route.ts': "import { s } from '@/services/s';\nexport const GET = () => s;\n" }, /서버 라우트에서는 src\/ui/);
  expectFail({ 'app/page.tsx': "import { h } from '@/ui/handler';\nexport default function Page() { return h; }\n" }, /src\/views 의 조각만/);
});

test('R9: 화면 코드는 NEXT_PUBLIC_ 환경 변수만, 그것도 shared/config 에서만 읽는다', () => {
  expectFail({ 'src/shared/config/index.ts': 'export const k = process.env.SECRET_KEY;\n' }, /NEXT_PUBLIC_ 로 시작하는 환경 변수만/);
  expectFail({ 'src/entities/memo/api/list.ts': "export const k = process.env.NEXT_PUBLIC_BASE;\n" }, /src\/shared\/config 에서만/);
});

test('R9: src 바로 아래에 허용되지 않은 폴더가 있으면 실패한다', () => {
  expectFail({ 'src/components/Button.tsx': 'export {};\n' }, /허용된 폴더가 아닙니다/);
});

test('R9: 주석 속 fetch·환경 변수 언급과 테스트 파일은 무시한다', () => {
  const ok = run(SCREEN_BASE, {
    'src/entities/memo/ui/MemoList.tsx': "// fetch('/x') 와 process.env.SECRET 은 여기서 쓰지 않는다\n/* axios 도 마찬가지 */\nexport const MemoList = 1;\n",
    'src/entities/memo/ui/MemoList.test.tsx': "import { HomePage } from '@/views/home';\nexport const t = HomePage;\n",
  });
  assert.equal(ok.code, 0, ok.out);
});

test('R10: DB 구조 위반을 막고, 주석·문자열 속 단어와 올바른 SQL 은 통과한다', () => {
  const sql = (body: string) => ({ 'db/migrations/001_init.sql': body });
  const ok = run(SERVER_BASE, sql("-- team REFERENCES 는 주석\nCREATE TABLE memo (id uuid PRIMARY KEY, amount bigint, note varchar(20) DEFAULT 'serial', created_at timestamptz, updated_at timestamp with time zone);\n"));
  assert.equal(ok.code, 0, ok.out);
  for (const [body, pattern] of [
    ['CREATE TABLE a (b_id uuid REFERENCES b(id));', /외래 키/],
    ['CREATE TABLE a (id bigserial PRIMARY KEY);', /순번/],
    ['CREATE TABLE a (id bigint GENERATED ALWAYS AS IDENTITY);', /순번/],
    ['CREATE TABLE a (at timestamp);', /timestamptz/],
    ['CREATE TABLE a (price double precision);', /근사값/],
    ["CREATE TYPE s AS ENUM ('a');", /ENUM/],
  ] as [string, RegExp][]) {
    const r = run(SERVER_BASE, sql(body));
    assert.equal(r.code, 1, body);
    assert.match(r.out, /\[R10\]/);
    assert.match(r.out, pattern);
  }
  assert.match(run(SERVER_BASE, { 'db/migrations/Init.sql': 'SELECT 1;' }).out, /\[R10\].*파일 이름/);
});

test('R10: 논리 FK 는 관계 주석과 인덱스가 있어야 통과한다', () => {
  const NOTE = '-- 관계: item.shop_id -> shop.id (논리 FK)\n-- 의미: 지금 있어야 하는 참조\n-- 삭제 정책: 막는다\n';
  const TABLES = 'CREATE TABLE shop (id uuid PRIMARY KEY);\nCREATE TABLE item (id uuid PRIMARY KEY, shop_id uuid NOT NULL, amount numeric(10, 2), erp_product_id varchar(40));\n';
  const INDEX = 'CREATE INDEX ix_item_shop_id ON item (shop_id);\n';
  const check = (...files: string[]) => run(SERVER_BASE, Object.fromEntries(files.map((sql, i) => [`db/migrations/00${i + 1}_step.sql`, sql])));
  for (const files of [[NOTE + TABLES + INDEX], [TABLES, NOTE + INDEX], [NOTE + TABLES.replace('numeric(10, 2)', 'numeric(10, 2), UNIQUE (shop_id, amount)')]]) {
    const r = check(...files);
    assert.equal(r.code, 0, r.out);
  }
  assert.match(check(TABLES + INDEX).out, /논리 FK 주석.*item\.shop_id/);
  assert.match(check(NOTE.replace(/-- 삭제.*\n/, '') + TABLES + INDEX).out, /논리 FK 주석/);
  assert.match(check(NOTE + TABLES).out, /인덱스가 없습니다.*item\.shop_id/);
  assert.match(check('CREATE TABLE shop (id uuid PRIMARY KEY);\nCREATE TABLE item (id uuid PRIMARY KEY);\nALTER TABLE item ADD COLUMN shop_id uuid;').out, /item\.shop_id/);
});
