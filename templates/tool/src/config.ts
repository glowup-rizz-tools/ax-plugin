// 설정은 이 파일에서만 환경 변수를 읽는다(다른 파일에서 process.env 직접 사용 금지: check:standards가 막는다).
export interface Config {
  port: number;
  toolId: string;
  appVersion: string;
  production: boolean;
  // Supabase 의 Session pooler 주소. 없으면(로컬·테스트) 메모리 저장소를 쓴다.
  databaseUrl: string | null;
  databaseCaCert: string | null;
  // 도구 전용 스키마 이름. 비우면 도구 이름에서 만든다(ax-my-tool → ax_my_tool).
  dbSchema: string;
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): Config {
  const toolId = env.TOOL_ID || '__TOOL_ID__';
  const dbSchema = (env.DB_SCHEMA || toolId).toLowerCase().replaceAll('-', '_');
  if (!/^[a-z_][a-z0-9_]{0,62}$/.test(dbSchema)) throw new Error('DB_SCHEMA 는 소문자·숫자·밑줄만 쓸 수 있습니다');
  return {
    port: Number(env.PORT ?? 3000),
    toolId,
    appVersion: env.APP_VERSION ?? 'dev',
    production: env.NODE_ENV === 'production',
    databaseUrl: env.DATABASE_URL || null,
    databaseCaCert: env.DATABASE_CA_CERT || null,
    dbSchema,
  };
}
