// 입력 규칙(화면에서 먼저 알려 주는 용도). 최종 판단은 서버(services)가 한다.
export function validateMemo(text: string): true | string {
  const t = text.trim();
  if (t.length === 0) return '메모를 입력해 주세요';
  if (t.length > 100) return '메모는 100자까지 쓸 수 있습니다';
  return true;
}
