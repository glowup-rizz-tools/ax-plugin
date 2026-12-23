// 서버 설정은 이 파일에서만 환경 변수를 읽는다(다른 서버 파일에서 process.env 직접 사용 금지: 표준 점검 R6이 막는다).
// 화면 코드가 읽는 NEXT_PUBLIC_ 변수는 src/shared/config 에서만 읽는다(표준 4).
import path from 'node:path';

export interface Config {
  toolId: string;
  appVersion: string;
  production: boolean;
  // Supabase 의 Session pooler 주소. 없으면(로컬·테스트) 메모리 저장소를 쓴다.
  databaseUrl: string | null;
  databaseCaCert: string | null;
  // 도구 전용 스키마 이름. 비우면 도구 이름에서 만든다(ax-my-tool → ax_my_tool).
  dbSchema: string;
  // 표 변경 파일 위치. 컨테이너에서는 실행 폴더(/app) 아래 db/migrations 다.
  migrationsDir: string;
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): Config {
  const toolId = env.TOOL_ID || '__TOOL_ID__';
  const dbSchema = (env.DB_SCHEMA || toolId).toLowerCase().replaceAll('-', '_');
  if (!/^[a-z_][a-z0-9_]{0,62}$/.test(dbSchema)) throw new Error('DB_SCHEMA 는 소문자·숫자·밑줄만 쓸 수 있습니다');
  return {
    toolId,
    appVersion: env.APP_VERSION ?? 'dev',
    production: env.NODE_ENV === 'production',
    databaseUrl: env.DATABASE_URL || null,
    databaseCaCert: env.DATABASE_CA_CERT || null,
    dbSchema,
    migrationsDir: path.join(process.cwd(), 'db', 'migrations'),
  };
}
