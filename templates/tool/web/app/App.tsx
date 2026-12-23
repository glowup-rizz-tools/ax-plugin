// 화면 조립: 공통 설정(서버 데이터 저장소)과 주소 연결만 둔다. 화면 내용은 pages 에 둔다.
import { useState } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createBrowserRouter, RouterProvider } from 'react-router';
import { hasLogin } from '@/shared/config';
import { routes } from './routes';

export function App() {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1 } } }));
  const [router] = useState(() => createBrowserRouter(routes));
  return (
    <QueryClientProvider client={client}>
      {hasLogin && <form className="logout" method="post" action="/auth/logout"><button type="submit">로그아웃</button></form>}
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
