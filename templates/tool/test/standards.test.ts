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
  'test/a.test.ts': "import '@/pages/home';\n",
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

test('R2, R3: 틀의 자리 표시만 막고, 이름이나 설명에 든 todo 는 통과한다', () => {
  const meta = (change: object) => ({ 'ax-tool.json': JSON.stringify({ ...JSON.parse(String(SERVER_BASE['ax-tool.json'])), ...change }) });
  for (const change of [{ dept: 'TODO: 부서 이름' }, { purpose: 'TODO' }, { purpose: '' }, { data_classes: ['TODO: 고객 이름'] }, { external_connections: [{ name: 'TODO: 이름' }] }]) expectFail('R2', meta(change), /채워 주세요/);
  for (const change of [{ tool_id: 'ax-todo-list' }, { purpose: '팀 Todo 관리' }, { purpose: 'Todo 관리' }, { data_classes: ['TODO 목록'] }, { external_connections: [{ name: '카페24', note: '' }] }]) expectPass(SCREEN_BASE, meta(change));
  expectFail('R3', { OWNERS: 'owner: TODO: 이름\n' }, /owner/);
  expectFail('R3', { OWNERS: 'owner:\n' }, /owner/);
  expectPass(SCREEN_BASE, { OWNERS: 'owner: todo@x.com\n' });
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

test('R9: 옛 화면을 그대로 끼워 넣은 것은 전환으로 보지 않는다', () => {
  const OLD = '<!doctype html><html><body><script>render()</script></body></html>\n';
  expectPass(SCREEN_BASE, { 'web/index.html': '<div id="root"></div>\n<script type="module" src="/app/main.tsx"></script>\n', 'web/public/logo.svg': '<svg/>\n', 'docs/guide.html': OLD, 'node_modules/x/a.html': OLD });
  for (const file of ['web/public/legacy/index.html', 'legacy/old.htm', 'server/views/main.html']) expectFail('R9', { [file]: OLD }, /옛 화면/);
  expectFail('R9', { 'web/public/legacy/app.js': 'render();\n' }, /옛 화면/);
  expectFail('R9', { 'web/index.html': OLD }, /web\/index\.html/);
  expectFail('R9', { 'web/index.html': '<script src="/legacy/app.js"></script>\n' }, /web\/index\.html/);
  for (const code of ['const p = `<!DOCTYPE html><html></html>`;', 'export const P = () => <iframe srcDoc={old} />;', 'export const P = () => <div dangerouslySetInnerHTML={{ __html: old }} />;'])
    expectFail('R9', { 'web/pages/home/ui/HomePage.tsx': `${code}\n` }, /옛 화면/);
  expectFail('R9', { 'server/http/page.ts': 'export const page = `<!doctype html><p>x</p>`;\n' }, /옛 화면/);
  for (const file of ['web/public/legacy/dist/index.html', 'web/public/docs/old.html']) expectFail('R9', { [file]: OLD }, /옛 화면/);
  for (const code of ['export const draw = (el: Element) => { el.innerHTML = `<h1>정산</h1>`; };', "export const add = (el: Element) => el.insertAdjacentHTML('beforeend', old);", 'export const p = `<html><body>x</body></html>`;'])
    expectFail('R9', { 'web/shared/lib/index.ts': `${code}\n` }, /옛 화면/);
  expectPass(SCREEN_BASE, { 'web/shared/lib/index.ts': "export const clear = (el: Element) => { el.innerHTML = ''; };\n" });
  // 메일 본문, 라이브러리 작업 파일, 다른 프로그램이 만든 폴더는 옛 화면이 아니다
  expectPass(SCREEN_BASE, { 'server/adapters/mail.ts': 'export const mail = `<!doctype html><html><p>안내</p></html>`;\n', 'server/adapters/notice.html': OLD, 'web/public/pdf.worker.min.mjs': 'x;\n', 'web/public/pdfjs/pdf.worker.min.mjs': 'x;\n', 'web/public/mockServiceWorker.js': 'x;\n', 'web/public/sw.js': 'x;\n', 'venv/lib/a.html': OLD, 'coverage/index.html': OLD, 'playwright-report/index.html': OLD });
  expectPass(SCREEN_BASE, { 'web/index.html': "<!-- <script> 는 하나만 둔다 -->\n<script type='module' src='./app/main.tsx'></script>\n" });
});

test('R4: 서버와 화면은 TypeScript 로만 쓰고 타입 검사를 끄지 않는다', () => {
  for (const file of ['server/services/old.js', 'web/shared/lib/old.jsx', 'server/domain/old.mjs']) expectFail('R4', { [file]: 'export {};\n' }, /TypeScript/);
  expectFail('R4', { 'server/services/s.ts': '// @ts-nocheck\nexport const s = 1;\n' }, /ts-nocheck/);
});

test('R1: 기능 표에 남은 줄이 있으면 통과하지 못한다', () => {
  const table = (state: string) => ({ 'docs/ARCHITECTURE.md': `| 화면 | 기능 | 상태 |\n|---|---|---|\n| 정산 | 월 합계 | ${state} |\n| 상품 | 목록 | 확인함 |\n` });
  for (const state of ['남음', '**남음**', '`남음`', '⬜ 남음', '일부 옮김(차트 남음)', '남음(다음 차례)']) expectFail('R1', table(state), /아직 옮기지 않은 기능이 1개.*정산/);
  for (const state of ['옮김', '보류(파일 저장소)']) expectPass(SCREEN_BASE, table(state));
  const doc = (text: string) => ({ 'docs/ARCHITECTURE.md': text });
  for (const text of ['| 화면 항목 | 저장 위치 | 근거 |\n|---|---|---|\n| 남음 수량 표시 | 계산 | 재고 화면 |\n', '| 화면 | 기능 | 상태 |\n|---|---|---|\n| 재고 | 남음 수량 표시 | 확인함 |\n\n| 상태 | 개수 |\n|---|---|\n| 남음 | 0 |\n', '| 기능 | 상태 |\n|---|---|\n| 재고 표시 | 재고 남음/품절 |\n', '원본 폴더: /a/b\n실제 자료: 없음\n\n| 기능 | 상태 |\n|---|---|\n| 정렬(이름\\|날짜) | 옮김 |\n'])
    expectPass(SCREEN_BASE, doc(text));
  for (const state of ['진행 중', '미완료', '']) expectFail('R1', doc(`원본 폴더: /a/b\n실제 자료: 없음\n\n| 화면 | 기능 | 상태 |\n|---|---|---|\n| 정산 | 월 합계 | ${state} |\n`), /아직 옮기지 않은 기능이 1개/);
  expectFail('R1', doc('원본 폴더: /a/b\n실제 자료: 없음\n\n| 화면 | 하는 일 | 진행 |\n|---|---|---|\n| 정산 | 월 합계 | 남음 |\n'), /기능 표/);
  expectPass(SCREEN_BASE, doc('원본 폴더: /a/b\n실제 자료: 없음\n\n| 화면 | 기능 | 상태 |\n|:--|---|---|\n| 정산 | 월 합계 | ✅ 확인함 |\n'));
});

test('R1: 전환한 도구는 실제 자료를 옮겼는지 적는다', () => {
  const doc = (line: string) => ({ 'docs/ARCHITECTURE.md': `원본 폴더: /a/b\n${line}\n| 화면 | 기능 | 상태 |\n|---|---|---|\n| 정산 | 월 합계 | 확인함 |\n` });
  for (const line of ['', '실제 자료:']) expectFail('R1', doc(line), /실제 자료/);
  for (const line of ['실제 자료: 안 옮김(개발팀 답 기다림)', '**실제 자료:** 2026-12-24 옮김(12건)']) expectPass(SCREEN_BASE, doc(line));
});

test('R7: 화면마다, API 주소마다 시험이 있어야 한다', () => {
  expectFail('R7', { 'web/pages/sales/index.ts': 'export const SalesPage = 1;\n' }, /화면 시험.*pages\/sales/);
  expectFail('R7', { 'web/pages/sales/index.ts': 'export const SalesPage = 1;\n', 'test/standards.test.ts': "'web/pages/sales/index.ts'\n" }, /화면 시험/);
  const app = { 'server/app.ts': "api.use('/memos', memoRouter);\napi.use(express.json());\n" };
  expectFail('R7', app, /API 시험.*\/memos/, SERVER_BASE);
  expectFail('R7', { 'server/app.ts': "api.use('/push/sales', createSalesPushRouter(service));\n", 'test/gate.test.ts': "'/api/push/sales'\n" }, /API 시험.*push\/sales/, SERVER_BASE);
  expectPass(SERVER_BASE, { ...app, 'test/a.test.ts': 'await fetch(`${base}/api/memos`);\n' });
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

test('R10: 여러 종류의 자료를 이름과 값으로만 담는 표를 막는다', () => {
  expectFail('R10', sql(`CREATE TABLE board (${ID}, collection varchar(200), record_key varchar(300), content text NOT NULL);`), /업무 대상별 표.*board/, SERVER_BASE);
  expectFail('R10', sql(`CREATE TABLE board (${ID}, storage_key text, value jsonb);`), /업무 대상별 표/, SERVER_BASE);
  expectPass(SERVER_BASE, sql(`CREATE TABLE slack_send (${ID}, request_key varchar(64) UNIQUE, content text);\nCREATE TABLE art (${ID}, collection varchar(20), title text);`));
  for (const cols of ['key text, value jsonb', 'data_type varchar(20), data jsonb', 'kind varchar(20), payload jsonb', 'doc_type text, doc_key text, content jsonb', 'store_name text, legacy_id text, data jsonb', 'storage_key text, storage_value text', "collection varchar(200), record_key varchar(300), owner_email varchar(255) DEFAULT '', content text, revision integer", 'collection text, record_key text, content varchar(5000), created_by text, CONSTRAINT uk_x UNIQUE (collection, record_key)'])
    expectFail('R10', sql(`CREATE TABLE app_state (${ID}, ${cols});`), /업무 대상별 표/, SERVER_BASE);
  for (const table of ['cafe24_order_raw (ID, item_key text, payload jsonb, received_at timestamptz)', 'app_setting (ID, key text, value text)', 'lookbook_copy (ID, brand text, collection text, title text, content text)', 'inspection_answer (ID, inspected_date date, item_key text, value text)', 'notice (ID, kind varchar(16), content text)', 'webhook_log (ID, event_type text, payload jsonb, received_at timestamptz)', 'webhook_event (ID, event_type varchar(50), payload jsonb, created_at timestamptz)', 'message_template (ID, key varchar(50) UNIQUE, body text)', 'inventory (ID, store_name varchar(100), item_key varchar(50), quantity bigint, price bigint, state varchar(20))', 'store_visit (ID, store_name text, item_key text, visited_date date, content text)'])
    expectPass(SERVER_BASE, sql(`CREATE TABLE ${table.replace('ID', ID)};`));
  expectPass(SERVER_BASE, sql(`CREATE TABLE board (${ID}, key text, value jsonb);`, 'DROP TABLE IF EXISTS board;'));
  expectPass(SERVER_BASE, sql('CREATE TABLE board (id serial PRIMARY KEY, title text NOT NULL);', 'DROP TABLE board;'));
  expectPass(SERVER_BASE, sql(`CREATE TABLE a (${ID}, key text, value jsonb);\nCREATE TABLE b (${ID}, key text, value jsonb);`, 'DROP TABLE IF EXISTS a, public.b CASCADE;'));
  expectFail('R10', sql('DROP TABLE IF EXISTS board; CREATE TABLE board (id serial PRIMARY KEY, title text NOT NULL);'), /id 는/, SERVER_BASE);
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
