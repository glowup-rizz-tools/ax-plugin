// 서버 호출 도우미. fetch 는 api 구역에서만 쓴다(표준 4).
import { apiBase } from '@/shared/config';

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

// 응답은 unknown 으로 돌려준다. 부르는 쪽이 모양을 확인하고 쓴다(entities 의 model).
export async function requestJson(path: string, { method = 'GET', body }: { method?: string; body?: unknown } = {}): Promise<unknown> {
  const res = await fetch(`${apiBase}${path}`, {
    method,
    cache: 'no-store',
    headers: body === undefined ? {} : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const message = (data as { error?: unknown } | null)?.error;
    throw new ApiError(res.status, typeof message === 'string' ? message : `요청에 실패했습니다(${res.status})`);
  }
  return data;
}
