// 서버 설정. 환경 변수는 이 파일에서만 읽는다(표준 점검 R6).
import path from 'node:path';

const ROOT = path.resolve(import.meta.dirname, '..');

export interface Config {
  port: number;
  host: string;
  toolId: string;
  appVersion: string;
  production: boolean;
  // Supabase 의 Session pooler 주소. 없으면(내 컴퓨터·테스트) 내장 PostgreSQL 을 쓰고, 끄면 사라진다.
  databaseUrl: string | null;
  databaseCaCert: string | null;
  // 도구 전용 스키마 이름. 비우면 도구 이름에서 만든다(ax-my-tool → ax_my_tool).
  dbSchema: string;
  migrationsDir: string;
  webDir: string;
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): Config {
  const toolId = env.TOOL_ID || '__TOOL_ID__';
  const dbSchema = (env.DB_SCHEMA || toolId).toLowerCase().replaceAll('-', '_');
  if (!/^[a-z_][a-z0-9_]{0,62}$/.test(dbSchema)) throw new Error('DB_SCHEMA 는 소문자·숫자·밑줄만 쓸 수 있습니다');
  return {
    port: Number(env.PORT ?? 3000),
    host: env.HOST || '0.0.0.0',
    toolId,
    appVersion: env.APP_VERSION ?? 'dev',
    production: env.NODE_ENV === 'production',
    databaseUrl: env.DATABASE_URL || null,
    databaseCaCert: env.DATABASE_CA_CERT || null,
    dbSchema,
    migrationsDir: path.join(ROOT, 'db', 'migrations'),
    webDir: path.join(ROOT, 'dist'),
  };
}
