# __TOOL_ID__ (AX 화면 도구 템플릿)

화면이 있는 AX 도구의 시작 틀입니다(Next.js + TypeScript). 새 도구는 이 틀을 복사해 만들어지며(`ax-create --web`), **개발팀 표준**(서버 코드는 표준 2, 화면 코드는 표준 4)을 따라야 배포됩니다.

## 실행
```
npm ci
npm run typecheck && npm run lint && npm test
npm run dev          # http://localhost:3000
```

## 구조
```
app/            Next.js 라우팅 전용(얇게). 화면은 src/views 를 연결만 한다
src/
  views/        화면 한 장(예: home)
  widgets/      여러 조각을 묶은 화면 덩어리(예: memo-board)
  features/     사용자 행동 하나(예: add-memo)
  entities/     업무 대상과 그 표시·조회(예: memo)
  shared/       어디서나 쓰는 것(api: 서버 호출, config: 화면 설정, ui: 공용 부품)
  ui/ services/ repositories/ adapters/ domain/   서버 코드(표준 2)
```
- 화면은 위에서 아래로만 가져옵니다: `views → widgets → features → entities → shared`. 같은 층의 다른 조각은 가져오지 않고, 다른 조각은 `index.ts`로만 가져옵니다.
- 서버 호출(`fetch`)은 `api/` 구역에서만 합니다. 화면 코드는 `NEXT_PUBLIC_` 환경 변수만 읽고, 그것도 `src/shared/config`에서만 읽습니다.
- 서버 규칙(DB·비밀값)은 `src/` 서버 코드에서만 다룹니다. `app/api/**/route.ts`는 `src/ui`의 핸들러를 연결만 합니다.
- 자세한 규칙: `docs/ARCHITECTURE.md`, 표준 문서(ax-plugin 저장소 `standards/04-frontend.md`).

## 새 화면 넣는 순서
`entities`(업무 대상) → `features`(행동) → `widgets`(묶음, 필요할 때만) → `views`(화면 한 장) → `app/`(라우트 연결) → 테스트

## 데이터 저장
- 데이터는 Supabase(PostgreSQL)의 도구 전용 스키마에 저장합니다. 연결은 `ax-deploy`가 돕고, 확인은 `npm run db:check`로 합니다. 표 구조 규칙은 표준 문서 `05-database.md`입니다.
- 코드는 `src/repositories/`에서만 DB에 접속합니다. 표는 `db/migrations/NNN_이름.sql`에 쓰고, 서버가 처음 요청을 받을 때 번호 순서로 한 번씩 적용합니다(이미 적용한 파일은 고치지 말고 새 번호 파일을 추가).
- `DATABASE_URL`이 없으면 로컬·테스트에서는 메모리에 저장하므로 재시작하면 사라집니다. 배포 환경에서는 오류를 냅니다.
- 개인정보·급여·계약 정보를 다루려면 먼저 개발팀과 상의합니다.

## 누가 열 수 있나
- 접속 비밀번호(`TOOL_PASSWORD`)를 아는 사람만 열 수 있습니다. `TOOL_ALLOWED_EMAILS`에 이메일을 적으면 그 사람만 들어옵니다.
- `platform/gate.mjs`(고치지 않는 파일)가 앞에서 비밀번호를 확인하고 앱에 입력한 이메일을 `x-ax-user` 헤더로 넘깁니다. 비밀번호를 함께 쓰므로 본인 확인은 아닙니다.

## 새 도구로 쓸 때 꼭 고칠 것
1. `ax-tool.json`(도구 ID·담당자·목적·다루는 데이터·외부 연결)과 `OWNERS`
2. `docs/ARCHITECTURE.md`, `docs/RUNBOOK.md` 내용
3. 샘플(메모) 화면은 지우고 내 업무에 맞는 대상·행동으로 바꾸기
4. 비밀값은 코드·레포에 넣지 않기(환경 변수 예시 파일에는 이름만)
