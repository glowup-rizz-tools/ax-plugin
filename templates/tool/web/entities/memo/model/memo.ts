// 업무 대상 "메모"의 화면용 타입과, 서버 응답이 약속한 모양인지 확인하는 함수.
export interface Memo {
  id: string; // DB 는 bigint 지만 화면에는 문자열로 온다. 숫자로 바꾸지 않는다(큰 수가 깨진다)
  text: string;
}

export function parseMemoList(value: unknown): Memo[] {
  const rows = (value as { rows?: unknown } | null)?.rows;
  if (!Array.isArray(rows)) throw new Error('서버 응답 모양이 다릅니다');
  return rows.map((r: unknown) => {
    const { id, text } = (r ?? {}) as Record<string, unknown>;
    if (typeof id !== 'string' || typeof text !== 'string') throw new Error('서버 응답 모양이 다릅니다');
    return { id, text };
  });
}
