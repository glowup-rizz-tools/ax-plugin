// 데이터베이스 연결 확인(읽기만). 주소와 비밀번호는 출력하지 않는다. 사용: pnpm run db:check
import fs from 'node:fs';
import pg from 'pg';

const url = process.env.DATABASE_URL;
if (!url) { console.error('DATABASE_URL 이 비어 있습니다(.env.local 확인)'); process.exit(1); }
let host = '';
try { host = new URL(url).hostname; } catch { console.error('DATABASE_URL 형식이 올바르지 않습니다. 비밀번호에 특수 문자가 있으면 주소용으로 바꿔 적어야 합니다'); process.exit(1); }
const local = ['localhost', '127.0.0.1'].includes(host);
const ca = process.env.DATABASE_CA_CERT;
const tool = JSON.parse(fs.readFileSync('ax-tool.json', 'utf8')).tool_id;
const schema = (process.env.DB_SCHEMA || process.env.TOOL_ID || tool).toLowerCase().replaceAll('-', '_');
const client = new pg.Client({ connectionString: url, ssl: local ? false : ca ? { ca } : { rejectUnauthorized: false }, connectionTimeoutMillis: 15000 });
try {
  await client.connect();
  const v = await client.query('SHOW server_version');
  const t = await client.query("SELECT table_name FROM information_schema.tables WHERE table_schema = $1 AND table_type = 'BASE TABLE' ORDER BY 1", [schema]);
  console.log(`연결 성공: PostgreSQL ${v.rows[0].server_version}, 스키마 ${schema}`);
  if (t.rows.length === 0) console.log('아직 표가 없습니다(앱이 처음 켜지거나 요청을 받을 때 만들어집니다)');
  for (const { table_name: n } of t.rows) {
    const c = await client.query(`SELECT count(*)::text AS n FROM ${client.escapeIdentifier(schema)}.${client.escapeIdentifier(n)}`);
    console.log(` - ${n}: ${c.rows[0].n}행`);
  }
} catch (e) {
  const hint = {
    '28P01': '비밀번호가 다릅니다',
    ENOTFOUND: '주소를 찾을 수 없습니다(주소를 다시 복사하고, Supabase 프로젝트가 일시 중지됐는지 확인하세요)',
    ENETUNREACH: 'Direct 주소로는 연결되지 않습니다. Session pooler 주소를 쓰세요',
  }[e.code];
  console.error(`연결 실패: ${hint ?? e.code ?? '원인을 알 수 없는 오류'}`);
  process.exitCode = 1;
} finally {
  await client.end().catch(() => {});
}
