// 주소와 화면을 잇는 표. 도구를 합칠 때 이 목록을 그대로 가져가 메뉴 아래에 붙인다.
import type { RouteObject } from 'react-router';
import { HomePage } from '@/pages/home';

export const routes: RouteObject[] = [
  { path: '/', element: <HomePage /> },
  { path: '*', element: <main><h1>없는 화면입니다</h1><a href="/">처음으로</a></main> },
];
