// services 계층: 업무 규칙. 저장소를 통해서만 데이터를 읽고 쓰며 HTTP 를 알지 못한다.
import { InputError } from '../domain/errors.ts';
import type { Memo } from '../domain/memo.ts';
import type { MemoRepository } from '../repositories/memoRepository.ts';

export function createMemoService(repo: MemoRepository) {
  return {
    list: (): Promise<Memo[]> => repo.list(),
    async add(text: unknown, createdBy: string): Promise<Memo> {
      const t = typeof text === 'string' ? text.trim() : '';
      if (t.length === 0 || t.length > 100) throw new InputError('메모는 1~100자로 입력해 주세요');
      return repo.add(t, createdBy);
    },
  };
}
export type MemoService = ReturnType<typeof createMemoService>;
