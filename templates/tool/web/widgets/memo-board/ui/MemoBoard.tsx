// 여러 조각을 묶은 화면 덩어리: 메모 목록(entities) + 메모 추가(features).
import { useQuery } from '@tanstack/react-query';
import { MemoList, memoListQuery } from '@/entities/memo';
import { AddMemoForm } from '@/features/add-memo';

export function MemoBoard() {
  const memos = useQuery(memoListQuery());
  return (
    <section>
      <AddMemoForm />
      {/* 불러오는 중, 실패, 빈 목록을 구분해 보여 준다. 실패를 빈 목록처럼 보이게 하지 않는다 */}
      {memos.isPending ? <p>불러오는 중입니다</p> : null}
      {memos.isError ? <p className="error" role="alert">목록을 불러오지 못했습니다. {memos.error.message}</p> : null}
      {memos.data ? <MemoList memos={memos.data} /> : null}
    </section>
  );
}
