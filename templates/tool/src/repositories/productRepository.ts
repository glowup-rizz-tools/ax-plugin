// 저장소 계층: 데이터 접근은 여기에만 둔다(DB 드라이버 호출).
// DATABASE_URL이 있으면 Supabase(PostgreSQL)의 도구 전용 스키마에 저장하고, 없으면(로컬·테스트) 메모리에 저장한다. 배포 환경에서는 DATABASE_URL이 꼭 있어야 한다.
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import pg from 'pg';
import type { Config } from '../config.ts';
import type { Product } from '../domain/product.ts';

export interface ProductRepository {
  list(): Promise<Product[]>;
  add(name: string): Promise<Product>;
}

export function createInMemoryProductRepository(): ProductRepository {
  const rows: Product[] = [];
  return {
    list: async () => [...rows],
    add: async (name) => { const p = { id: randomUUID(), name }; rows.push(p); return p; },
  };
}

// 쿼리만 쓰는 최소 인터페이스(시험에서 가짜로 바꿀 수 있게)
export interface Queryable { query(text: string, params?: unknown[]): Promise<{ rows: any[] }>; }

const LOCK_KEY = 74120001; // 마이그레이션 동시 실행 방지용 고정 키(서버 여러 대가 함께 시작해도 안전)

// db/migrations/*.sql 을 번호 순서로 적용한다. 이미 적용한 파일은 건너뛴다(멱등).
export async function runMigrations(pool: { connect(): Promise<Queryable & { release(): void }> }, dir: string, schema = 'public'): Promise<string[]> {
  const files = fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
  const client = await pool.connect();
  const applied: string[] = [];
  try {
    await client.query('SELECT pg_advisory_lock($1)', [LOCK_KEY]);
    if (schema !== 'public') await client.query(`CREATE SCHEMA IF NOT EXISTS "${schema}"`);
    await client.query('CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())');
    const done = new Set((await client.query('SELECT version FROM schema_migrations')).rows.map((r) => r.version as string));
    for (const f of files) {
      if (done.has(f)) continue;
      await client.query('BEGIN');
      try {
        await client.query(fs.readFileSync(`${dir}/${f}`, 'utf8'));
        await client.query('INSERT INTO schema_migrations(version) VALUES($1)', [f]);
        await client.query('COMMIT');
      } catch (e) { await client.query('ROLLBACK'); throw e; }
      applied.push(f);
    }
  } finally {
    try { await client.query('SELECT pg_advisory_unlock($1)', [LOCK_KEY]); } catch { /* 연결이 끊겨도 잠금은 함께 풀린다 */ }
    client.release();
  }
  return applied;
}

export function createPgProductRepository(db: Queryable, ready: () => Promise<unknown>): ProductRepository {
  return {
    async list() {
      await ready();
      const r = await db.query('SELECT id, name FROM product ORDER BY created_at, id');
      return r.rows.map((x) => ({ id: String(x.id), name: String(x.name) }));
    },
    async add(name) {
      await ready();
      const r = await db.query('INSERT INTO product(id, name) VALUES($1, $2) RETURNING id, name', [randomUUID(), name]);
      return { id: String(r.rows[0].id), name: String(r.rows[0].name) };
    },
  };
}

// 접속: Supabase 의 Session pooler(5432) 주소를 쓴다. Transaction pooler(6543)는 search_path·advisory lock 이 유지되지 않아 쓸 수 없다.
// DATABASE_CA_CERT(Supabase 에서 내려받은 인증서 내용)를 넣으면 서버 인증서까지 확인하고, 없으면 암호화만 한다. 내 컴퓨터의 DB는 TLS 없이 접속한다.
export function createPool(config: Config, url: string): pg.Pool {
  const local = ['localhost', '127.0.0.1'].includes(new URL(url).hostname);
  const ssl = local ? false : config.databaseCaCert ? { ca: config.databaseCaCert } : { rejectUnauthorized: false };
  const pool = new pg.Pool({ connectionString: url, ssl, max: 5 });
  // 도구마다 스키마를 나눠, 한 데이터베이스를 여러 도구가 써도 표 이름이 겹치지 않게 한다.
  pool.on('connect', (c) => { c.query(`SET search_path TO "${config.dbSchema}"`).catch(() => { /* 다음 쿼리에서 오류가 드러난다 */ }); });
  pool.on('error', () => { /* 쉬는 연결이 끊긴 것은 다음 요청에서 다시 연결한다 */ });
  return pool;
}

export function createProductRepository(config: Config): ProductRepository {
  if (!config.databaseUrl && config.production) throw new Error('DATABASE_URL 이 없습니다. 배포 환경에서는 메모리에 저장하지 않습니다(재시작하면 사라짐)');
  if (!config.databaseUrl) return createInMemoryProductRepository();
  const pool = createPool(config, config.databaseUrl);
  const dir = new URL('../../db/migrations', import.meta.url).pathname;
  let migrated: Promise<unknown> | null = null;
  // 마이그레이션은 처음 한 번만 하고, 실패하면 다음 요청에서 다시 시도한다.
  const ready = () => (migrated ??= runMigrations(pool, dir, config.dbSchema).catch((e) => { migrated = null; throw e; }));
  ready().catch(() => { /* 첫 요청에서 다시 시도한다 */ });
  return createPgProductRepository(pool, ready);
}
