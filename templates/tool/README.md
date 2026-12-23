# __TOOL_ID__ (AX 도구 템플릿)

화면이 없는 업무 도구의 시작 틀입니다. 새 도구는 이 틀을 복사해 만들어지며(`ax-create`), **개발팀 표준**을 따라야 배포됩니다.

## 실행
```
npm ci
npm run typecheck && npm test
npm start            # http://localhost:3000/healthz
```

## 구조(계층 경계)
`ui → services → repositories → domain` (자세한 규칙: docs/ARCHITECTURE.md, 표준 문서: ax-plugin 저장소 `standards/`)

## 데이터 저장
- 데이터는 Supabase(PostgreSQL)의 도구 전용 스키마에 저장합니다. 연결은 `ax-deploy`가 돕고, 확인은 `npm run db:check`로 합니다. 표 구조 규칙은 표준 문서 `05-database.md`입니다.
- 코드는 `src/repositories/`에서만 DB에 접속합니다. 표는 `db/migrations/NNN_이름.sql`에 쓰고, 서버가 시작할 때 번호 순서로 한 번씩 자동 적용됩니다(이미 적용한 파일은 고치지 말고 새 번호 파일을 추가).
- `DATABASE_URL`이 없으면 로컬·테스트에서는 메모리에 저장하므로 재시작하면 사라집니다. 배포 환경에서는 오류를 냅니다.
- 개인정보·급여·계약 정보를 다루려면 먼저 개발팀과 상의합니다.
- 확인: `POST /api/products` `{"name":"..."}` 로 추가, `GET /api/products` 로 목록.

## 누가 열 수 있나
- 접속 비밀번호(`TOOL_PASSWORD`)를 아는 사람만 열 수 있습니다. `TOOL_ALLOWED_EMAILS`에 이메일을 적으면 그 사람만 들어옵니다.
- `platform/gate.mjs`(고치지 않는 파일)가 앞에서 비밀번호를 확인하고 앱에 입력한 이메일을 `x-ax-user` 헤더로 넘깁니다. 비밀번호를 함께 쓰므로 본인 확인은 아닙니다.

## 새 도구로 쓸 때 꼭 고칠 것
1. `ax-tool.json`(도구 ID·담당자·목적·다루는 데이터·외부 연결)과 `OWNERS`
2. `docs/ARCHITECTURE.md`, `docs/RUNBOOK.md` 내용
3. 비밀값은 코드·레포에 넣지 않기(환경 변수 예시 파일에는 이름만)

`npm run lint`(표준 점검)가 통과해야 배포할 수 있습니다.
