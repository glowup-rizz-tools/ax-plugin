import type { Memo } from '../model/memo';

// 메모 목록 표시(보여 주기만 한다).
export function MemoList({ memos }: { memos: Memo[] }) {
  if (memos.length === 0) return <p>아직 메모가 없습니다.</p>;
  return <ul>{memos.map((m) => <li key={m.id}>{m.text}</li>)}</ul>;
}
