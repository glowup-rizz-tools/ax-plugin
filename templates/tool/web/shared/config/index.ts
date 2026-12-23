// 화면 설정. 환경 변수가 필요하면 여기서만 import.meta.env.VITE_... 로 읽는다(누구나 볼 수 있는 값만).
// 서버 주소의 앞부분. 도구를 합칠 때 '/api/도구이름' 처럼 이 한 곳만 바꾼다.
export const apiBase = '/api';

// 배포한 도구에만 회사 로그인이 있다. 로그아웃(/auth/logout)은 앞단 platform/gate.mjs 가 받는다.
export const hasLogin = import.meta.env?.PROD ?? false;
