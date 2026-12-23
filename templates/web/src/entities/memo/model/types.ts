// 업무 대상 "메모"의 화면용 타입. 서버 도메인(src/domain/memo.ts)과 모양이 같지만 화면 코드는 서버 코드를 가져오지 않는다.
export interface Memo {
  id: string;
  text: string;
}
