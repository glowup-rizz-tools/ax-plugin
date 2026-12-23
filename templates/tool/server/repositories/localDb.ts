// DB 주소가 없을 때(내 컴퓨터·테스트) 쓰는 내장 PostgreSQL. 실제 SQL 을 그대로 실행하고, 끄면 사라진다.
import type { Pool, Row } from './db.ts';

// 날짜와 bigint 는 운영 DB 와 똑같이 문자열로 받는다.
const asText = (v: string) => v;

export function createLocalPool(schema: string): Pool {
  const open = async () => {
    const { PGlite } = await import('@electric-sql/pglite');
    const db = await PGlite.create({ parsers: { 20: asText, 1082: asText } });
    await db.exec(`SET search_path TO "${schema}"`);
    return db;
  };
  let db: ReturnType<typeof open> | null = null;
  let last: Promise<void> = Promise.resolve();
  return {
    // 연결이 하나뿐이라, 앞에서 쓰는 쪽이 돌려줄 때까지 차례를 기다린다.
    async connect() {
      const before = last;
      let release = () => { /* 아래에서 바뀐다 */ };
      last = new Promise<void>((done) => { release = done; });
      await before;
      try {
        const lite = await (db ??= open());
        return {
          query: async (text, params) => ({ rows: params ? (await lite.query<Row>(text, params)).rows : ((await lite.exec(text)).at(-1)?.rows ?? []) as Row[] }),
          release,
        };
      } catch (e) { db = null; release(); throw e; }
    },
  };
}
