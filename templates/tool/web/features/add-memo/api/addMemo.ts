import { requestJson } from '@/shared/api';

export const addMemo = (text: string) => requestJson('/memos', { method: 'POST', body: { text } });
