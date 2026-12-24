// 주소와 화면을 잇는 표. 도구를 합칠 때 이 목록을 그대로 가져가 메뉴 아래에 붙이므로 주소를 / 로 시작하지 않는다.
import { Link, Outlet, type RouteObject } from 'react-router';
import { HomePage } from '@/pages/home';

export const routes: RouteObject[] = [{
  element: <div className="__TOOL_ID__"><Outlet /></div>,
  children: [
    { index: true, element: <HomePage /> },
    { path: '*', element: <main><h1>없는 화면입니다</h1><Link to="..">처음으로</Link></main> },
  ],
}];
