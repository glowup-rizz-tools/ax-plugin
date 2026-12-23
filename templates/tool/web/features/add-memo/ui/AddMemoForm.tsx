// 사용자 행동 하나: 메모 추가. 입력은 React Hook Form, 저장은 TanStack Query 가 맡는다.
import { useForm } from 'react-hook-form';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { memoListQuery } from '@/entities/memo';
import { addMemo } from '../api/addMemo';
import { validateMemo } from '../model/validate';

export function AddMemoForm() {
  const client = useQueryClient();
  const form = useForm<{ text: string }>({ defaultValues: { text: '' } });
  const save = useMutation({
    mutationFn: addMemo,
    retry: false, // 저장은 자동으로 다시 보내지 않는다(두 번 저장될 수 있다)
    onSuccess: () => { form.reset(); return client.invalidateQueries({ queryKey: memoListQuery().queryKey }); },
  });
  const problem = form.formState.errors.text?.message ?? save.error?.message;

  return (
    <form onSubmit={form.handleSubmit(({ text }) => { if (!save.isPending) save.mutate(text.trim()); })}>
      <input {...form.register('text', { validate: validateMemo })} placeholder="메모를 입력하세요" aria-label="메모" />
      <button type="submit" disabled={save.isPending}>추가</button>
      {problem ? <p className="error" role="alert">{problem}</p> : null}
    </form>
  );
}
