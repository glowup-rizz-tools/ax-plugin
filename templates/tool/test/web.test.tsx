// 화면 시험: 화면 한 장을 HTML 로 그려 본다. 불러오는 중·실패·빈 목록이 서로 다르게 보여야 한다.
import test from 'node:test';
import assert from 'node:assert/strict';
import { renderToString } from 'react-dom/server';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createMemoryRouter, RouterProvider } from 'react-router';
import { routes } from '@/app/routes';
import { HomePage } from '@/pages/home';
import { memoListQuery } from '@/entities/memo';

async function render(prepare?: (client: QueryClient) => unknown) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, retryOnMount: false } } });
  await prepare?.(client);
  const html = renderToString(<QueryClientProvider client={client}><HomePage /></QueryClientProvider>);
  client.clear();
  return html;
}
const { queryKey, queryFn } = memoListQuery();

test('불러오는 중, 빈 목록, 목록을 구분해 보여 준다', async () => {
  assert.match(await render(), /불러오는 중/);
  assert.match(await render((c) => c.setQueryData(queryKey, [])), /아직 메모가 없습니다/);
  assert.match(await render((c) => c.setQueryData(queryKey, [{ id: '1', text: '회의 준비' }])), /회의 준비/);
});

test('서버가 실패하거나 약속과 다른 응답을 주면 빈 목록이 아니라 오류를 보여 준다', async (t) => {
  for (const reply of [() => Response.json({ error: '점검 중' }, { status: 503 }), () => Response.json({ items: [] })]) {
    const fake = t.mock.method(globalThis, 'fetch', async () => reply());
    const html = await render((c) => c.prefetchQuery({ queryKey, queryFn }));
    assert.match(html, /불러오지 못했습니다/);
    assert.doesNotMatch(html, /아직 메모가 없습니다/);
    fake.mock.restore();
  }
});

test('도구를 합칠 때 routes 를 다른 주소 아래에 그대로 붙일 수 있다', () => {
  for (const [at, text] of [['/ax-demo', /불러오는 중/], ['/ax-demo/nope', /없는 화면입니다.*href="\/ax-demo"/]] as const) {
    const router = createMemoryRouter([{ path: '/ax-demo', children: routes }], { initialEntries: [at] });
    const client = new QueryClient();
    assert.match(renderToString(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>), text);
    client.clear();
  }
});
