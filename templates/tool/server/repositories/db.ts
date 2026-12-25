// DB 연결, 표 만들기(마이그레이션), 트랜잭션. 여러 저장소가 이 파일 하나를 함께 쓴다.
import fs from 'node:fs';
import path from 'node:path';
import pg from 'pg';
import type { Config } from '../config.ts';
import { createLocalPool } from './localDb.ts';

// 날짜(date)는 '2026-12-24' 글자 그대로 받는다. 기본값인 Date 로 받으면 서버 시간대에 따라 하루가 밀린다.
pg.types.setTypeParser(pg.types.builtins.DATE, (v) => v);

export type Row = Record<string, unknown>;
export type Query = (text: string, params?: unknown[]) => Promise<Row[]>;
export interface Db {
  query: Query;
  // 확인과 쓰기를 한 묶음으로 한다. 중간에 실패하면 모두 되돌린다. 논리 FK 의 잠금(FOR SHARE, FOR UPDATE)은 이 안에서만 뜻이 있다.
  tx<T>(work: (query: Query) => Promise<T>): Promise<T>;
  // 표 만들기가 끝났는지. /healthz 가 이것을 보고, 끝나지 않은 새 버전으로는 바뀌지 않게 한다.
  isReady(): boolean;
}
interface Client { query(text: string, params?: unknown[]): Promise<{ rows: Row[] }>; release(destroy?: boolean): void }
export interface Pool { connect(): Promise<Client> }

const RETRY_MS = 30_000; // 비밀번호가 틀린 채 자주 연결하면 Supabase 가 이 서버를 잠시 막는다
const LOCK_KEY = 74120001; // 서버 여러 대가 함께 시작해도 한 대만 표를 만들게 하는 고정 번호

async function inTransaction<T>(client: Client, work: () => Promise<T>): Promise<T> {
  await client.query('BEGIN');
  try {
    const result = await work();
    await client.query('COMMIT');
    return result;
  } catch (e) {
    await client.query('ROLLBACK').catch(() => { /* 연결이 끊겼으면 DB 가 스스로 되돌린다 */ });
    throw e;
  }
}

// db/migrations/*.sql 을 번호 순서로 한 번씩 적용한다.
export async function runMigrations(pool: Pool, dir: string, schema: string): Promise<string[]> {
  const files = fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
  const client = await pool.connect();
  const applied: string[] = [];
  try {
    await client.query('SELECT pg_advisory_lock($1)', [LOCK_KEY]);
    await client.query(`CREATE SCHEMA IF NOT EXISTS "${schema}"`);
    await client.query('CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())');
    const done = new Set((await client.query('SELECT version FROM schema_migrations')).rows.map((r) => String(r.version)));
    for (const f of files.filter((x) => !done.has(x))) {
      await inTransaction(client, async () => {
        await client.query(fs.readFileSync(path.join(dir, f), 'utf8'));
        await client.query('INSERT INTO schema_migrations (version) VALUES ($1)', [f]);
      }).catch((e: unknown) => { throw Object.assign(e as Error, { migration: f }); });
      applied.push(f);
    }
  } finally {
    await client.query('SELECT pg_advisory_unlock($1)', [LOCK_KEY]).catch(() => { /* 연결이 끊기면 잠금도 함께 풀린다 */ });
    client.release();
  }
  return applied;
}

// Supabase 의 Session pooler(5432) 주소를 쓴다. Transaction pooler(6543)는 스키마 설정과 잠금이 유지되지 않아 쓸 수 없다.
// DATABASE_CA_CERT 를 넣으면 서버 인증서까지 확인하고, 없으면 암호화만 한다. 내 컴퓨터의 DB는 암호화 없이 접속한다.
function createPool(config: Config, url: string): pg.Pool {
  const local = ['localhost', '127.0.0.1'].includes(new URL(url).hostname);
  const ssl = local ? false : config.databaseCaCert ? { ca: config.databaseCaCert } : { rejectUnauthorized: false };
  const pool = new pg.Pool({ connectionString: url, ssl, max: 5, connectionTimeoutMillis: 10_000 }); // 응답 없는 DB 를 끝없이 기다리지 않는다
  // 도구마다 스키마를 나눠, 한 데이터베이스를 여러 도구가 써도 표 이름이 겹치지 않게 한다.
  pool.on('connect', (c) => {
    c.on('error', () => { /* 쓰던 연결이 끊기면 그 요청만 실패한다. 처리하지 않으면 서버가 꺼진다 */ });
    c.query(`SET search_path TO "${config.dbSchema}"`).catch(() => { /* 다음 쿼리에서 오류가 드러난다 */ });
  });
  pool.on('error', () => { /* 쉬는 연결이 끊긴 것은 다음 요청에서 다시 연결한다 */ });
  return pool;
}

// 오류 문구에는 주소나 업무 자료가 들어 있을 수 있어 종류와 위치만 적는다.
function logFailure(e: unknown) {
  const { migration, name, code, table, column, constraint } = (e ?? {}) as Record<string, unknown>;
  console.error(JSON.stringify({ level: 'error', at: 'db/migrations', migration, name, code, table, column, constraint }));
}

export function connectDb(pool: Pool, migrate: () => Promise<unknown>): Db {
  let migrated: Promise<void> | null = null;
  let done = false;
  // 표 만들기는 처음 한 번만 하고, 실패하면 다음 요청에서 다시 시도한다.
  const ready = () => (migrated ??= migrate().then(() => { done = true; }, (e: unknown) => { migrated = null; throw e; }));
  // 관문은 /healthz 가 될 때까지 요청을 넘기지 않으므로 요청을 기다리지 않고 스스로도 다시 시도한다.
  const start = () => { ready().catch((e: unknown) => { logFailure(e); setTimeout(start, RETRY_MS).unref(); }); };
  start();
  async function withClient<T>(work: (client: Client) => Promise<T>): Promise<T> {
    await ready();
    const client = await pool.connect();
    try { return await work(client); } finally { client.release(); }
  }
  return {
    query: (text, params) => withClient(async (c) => (await c.query(text, params)).rows),
    tx: (work) => withClient((c) => inTransaction(c, () => work(async (text, params) => (await c.query(text, params)).rows))),
    isReady: () => done,
  };
}

export function createDb(config: Config): Db {
  if (!config.databaseUrl && config.production) throw new Error('DATABASE_URL 이 없습니다. 배포 환경에서는 내장 DB 를 쓰지 않습니다(재시작하면 사라짐)');
  const pool: Pool = config.databaseUrl ? createPool(config, config.databaseUrl) : createLocalPool(config.dbSchema);
  return connectDb(pool, () => runMigrations(pool, config.migrationsDir, config.dbSchema));
}
