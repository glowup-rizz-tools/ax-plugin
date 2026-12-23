// repositories 계층: 데이터 접근은 여기에만 둔다.
import type { Memo } from '../domain/memo.ts';
import type { Db, Row } from './db.ts';

export interface MemoRepository {
  list(): Promise<Memo[]>;
  add(text: string, createdBy: string): Promise<Memo>;
}

const toMemo = (r: Row): Memo => ({ id: String(r.id), text: String(r.text) });

export function createMemoRepository(db: Db): MemoRepository {
  return {
    list: async () => (await db.query('SELECT id, text FROM memo ORDER BY id')).map(toMemo),
    add: async (text, createdBy) => toMemo((await db.query('INSERT INTO memo (text, created_by) VALUES ($1, $2) RETURNING id, text', [text, createdBy]))[0]!),
  };
}
