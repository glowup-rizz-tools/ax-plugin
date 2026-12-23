// 화면 렌더링 시험: 화면 한 장(views)과 조각(entities)을 서버에서 HTML 로 그려 본다.
import test from 'node:test';
import assert from 'node:assert/strict';
import { renderToString } from 'react-dom/server';
import { HomePage } from '@/views/home';
import { MemoList } from '@/entities/memo';

test('첫 화면에 제목과 입력창이 보인다', () => {
  const html = renderToString(<HomePage />);
  assert.match(html, /메모/);
  assert.match(html, /placeholder="메모를 입력하세요"/);
  assert.match(html, /아직 메모가 없습니다/);
});

test('메모 목록은 받은 메모를 그린다', () => {
  const html = renderToString(<MemoList memos={[{ id: 'a', text: '회의 준비' }, { id: 'b', text: '자료 정리' }]} />);
  assert.match(html, /회의 준비/);
  assert.match(html, /자료 정리/);
});
