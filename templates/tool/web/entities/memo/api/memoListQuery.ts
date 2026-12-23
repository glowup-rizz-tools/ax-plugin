import { requestJson } from '@/shared/api';
import { parseMemoList } from '../model/memo';

// 조회 정의: 불러오기와 새로고침(무효화)에 같은 열쇠를 쓴다.
export const memoListQuery = () => ({
  queryKey: ['memo', 'list'],
  queryFn: async () => parseMemoList(await requestJson('/memos')),
});
