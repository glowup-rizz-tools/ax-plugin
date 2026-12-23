// domain 계층: 순수한 타입과 규칙만. 다른 계층을 가져오지 않는다.
export interface Memo {
  id: string; // DB 는 bigint. 큰 수가 깨지지 않게 문자열로 다룬다
  text: string;
}
