// 도메인 계층: 순수한 타입과 규칙만. 다른 계층(ui·services·repositories)을 가져오지 않는다.
export interface Product {
  id: string;
  name: string;
}
