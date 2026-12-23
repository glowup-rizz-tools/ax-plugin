import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createPgProductRepository, runMigrations } from '../src/repositories/productRepository.ts';

test('pg repository issues the expected SQL', async () => {
  const calls: Array<[string, unknown[] | undefined]> = [];
  const db = { query: async (t: string, p?: unknown[]) => { calls.push([t, p]); return { rows: t.startsWith('INSERT') ? [{ id: '7', name: 'x' }] : [{ id: '1', name: 'a' }] }; } };
  let readyCount = 0;
  const repo = createPgProductRepository(db, async () => { readyCount++; });
  assert.deepEqual(await repo.list(), [{ id: '1', name: 'a' }]);
  assert.deepEqual(await repo.add('x'), { id: '7', name: 'x' });
  assert.match(calls[0]![0], /FROM product /);
  assert.match(String(calls[1]![1]![0]), /^[0-9a-f-]{36}$/);
  assert.equal(calls[1]![1]![1], 'x');
  assert.equal(readyCount, 2);
});

test('migrations apply in order, skip applied ones, and take the advisory lock', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mig-'));
  fs.writeFileSync(path.join(dir, '002_b.sql'), 'SELECT 2');
  fs.writeFileSync(path.join(dir, '001_a.sql'), 'SELECT 1');
  const log: string[] = [];
  const client = {
    release() { log.push('release'); },
    query: async (t: string) => {
      log.push(t.split(/\s+/).slice(0, 2).join(' '));
      return { rows: t.startsWith('SELECT version') ? [{ version: '001_a.sql' }] : [] };
    },
  };
  const applied = await runMigrations({ connect: async () => client }, dir);
  assert.deepEqual(applied, ['002_b.sql']);
  assert.ok(log[0]!.includes('pg_advisory_lock'));
  assert.ok(log.includes('SELECT 2'));
  assert.ok(!log.includes('SELECT 1'));
  assert.equal(log.at(-1), 'release');
});
