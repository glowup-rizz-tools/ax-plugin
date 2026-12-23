// 사용자가 고칠 수 있는 오류. 이 문구만 화면에 그대로 보여 준다. 그 밖의 오류는 500 으로 처리한다.
export class InputError extends Error {
  status: number;
  constructor(message: string, status = 400) {
    super(message);
    this.name = 'InputError';
    this.status = status; // 400 잘못된 입력, 404 없는 대상, 409 이미 처리됨·다른 데이터가 쓰고 있음
  }
}
