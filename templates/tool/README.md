# __TOOL_ID__

(이 도구가 하는 일을 한 줄로 적기)

기술: Vite + React, Express, PostgreSQL, TypeScript

## 실행
```
pnpm install
pnpm run dev          # http://localhost:3000 (화면과 서버를 함께 띄운다)
pnpm run typecheck && pnpm run lint && pnpm test && pnpm run build
```

## 구조
```
server/   http → services → repositories → domain   서버(Express)
web/      app → pages → widgets → features → entities → shared   화면(React)
db/       표를 만드는 SQL
```
자세한 규칙은 `docs/ARCHITECTURE.md`에 있습니다.

## 새 기능을 넣는 순서
`db/migrations`(표) → `server/domain` → `server/repositories` → `server/services` → `server/http` → `server/app.ts`(연결) → `web/entities` → `web/features` → `web/pages` → `web/app/routes.tsx`(주소) → 테스트

## 데이터 저장
- 데이터는 Supabase(PostgreSQL)의 도구 전용 스키마에 저장합니다. 연결은 처음 배포할 때 하고, 확인은 `pnpm run db:check`로 합니다.
- 표는 `db/migrations/NNN_이름.sql`에 쓰고, 서버가 시작할 때 번호 순서로 한 번씩 적용합니다. 이미 적용한 파일은 고치지 말고 새 번호 파일을 추가합니다.
- `DATABASE_URL`이 없으면 로컬·테스트에서는 내장 PostgreSQL을 쓰고, 끄면 사라집니다. 배포 환경에서는 오류를 냅니다.
- 개인정보·급여·계약 정보를 다루면 `data_classes`와 `docs/DEPLOY.md`에 적습니다. 개발팀이 로그인을 등록할 때 봅니다.

## 누가 열 수 있나
- **회사 로그인을 한 사람 가운데 이 도구의 입장 권한을 받은 사람만** 열 수 있습니다. 도구와 사람은 개발팀이 회사 로그인 서버에 등록합니다.
- `platform/gate.mjs`(고치지 않는 파일)가 앞에서 로그인을 확인하고, 확인한 회사 이메일을 `x-ax-user` 헤더로 앱에 넘깁니다. 서버 코드는 `server/http/user.ts`로 읽습니다. 권한은 몇 분마다 다시 확인합니다.
- 들어온 사람은 모두 같은 데이터를 봅니다. 사람마다 볼 수 있는 범위가 달라야 하면 개발팀과 상의합니다.
- 내 컴퓨터(`pnpm run dev`)에서는 로그인 없이 열리고, 만든 사람은 `local@localhost`로 기록됩니다.

## 새 도구로 쓸 때 꼭 고칠 것
1. `ax-tool.json`(도구 ID·담당자·목적·다루는 데이터·외부 연결)과 `OWNERS`. 다루는 데이터(`data_classes`) 예: `["업무 기록"]`, `["연락처", "주문"]`, 없으면 `[]`
2. `docs/ARCHITECTURE.md`, `docs/RUNBOOK.md` 내용. 처음 배포하기 전에는 `docs/DEPLOY.md`
3. 견본(메모) 코드, 표, 테스트를 지우고 내 업무로 바꾸기
4. 비밀값은 코드·레포에 넣지 않기(환경 변수 예시 파일에는 이름만)

`pnpm run lint`(표준 점검), `pnpm run typecheck`(타입 검사), `pnpm test`가 모두 통과해야 배포할 수 있습니다.
