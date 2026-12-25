# 표준 1. 기술 스택 규칙

대상: 실무자가 만드는 **모든 업무 도구**. 목적은 나중에 개발팀이 이 도구들을 하나의 앱으로 합칠 때 같은 방식으로 읽고 고치고 운영할 수 있게 하는 것입니다. 자동 점검은 `pnpm run lint`(`scripts/check-standards.mjs`)가 합니다. 이 점검이나 타입 검사(`pnpm run typecheck`), 테스트(`pnpm test`)를 통과하지 못하면 `ax-deploy`가 **올리지 않습니다**.

## 기본 스택(승인된 템플릿 기준)
| 영역 | 표준 | 점검 규칙 |
|---|---|---|
| 언어 | **TypeScript 7 이상**(strict) | R4: `typescript` 7 이상, `tsconfig.json`의 `strict: true`. `server/`와 `web/`에는 `.js`, `.jsx` 파일과 `@ts-nocheck`를 두지 않는다. 타입 오류는 `ax-deploy`가 올리기 전에 `pnpm run typecheck`로 확인 |
| 런타임 | **Node.js 26**(LTS). 다른 버전으로는 설치되지 않는다 | R4: `package.json`의 `engines.node`와 `devEngines.runtime`이 `>=26 <27` |
| 패키지 관리 | **pnpm 12**. npm, yarn으로 설치하지 않는다 | R1: `package-lock.json`, `yarn.lock`이 있으면 실패. R4: `package.json`의 `packageManager` |
| 서버 | **Express 5**. API는 `/api` 아래 묶음 하나(`createApiRouter`)로 만든다 | R4: 다른 서버 틀이 있으면 실패. 구조는 [표준 2](02-layer-boundaries.md)(R6) |
| 화면 | **Vite + React**, 주소 연결은 React Router | R4: Next.js, Vue 등 다른 화면 틀이 있으면 실패. 구조는 [표준 4](04-frontend.md)(R9) |
| 서버 데이터 | **TanStack Query**. 서버에서 받은 값을 다른 저장소에 복사하지 않는다 | R4 |
| 입력 폼 | **React Hook Form** | 직접 확인 |
| 화면 상태 | 부품 안은 `useState`, 검색·필터·쪽 번호는 주소(URL). 멀리 떨어진 화면이 함께 쓰는 값이 실제로 생겼을 때만 **Zustand** | 직접 확인 |
| DB | PostgreSQL. **Supabase**에 두고 도구마다 전용 schema를 쓴다. Session pooler(5432) 주소로 서버에서만 접속 | 구조는 [표준 5](05-database.md)(R10), 비밀값은 레포에 금지(R8) |
| 파일 저장 | 기본 틀에 없음. 필요하면 개발팀과 상의(비공개 저장소, 서버를 거쳐 접근) | 라이브러리는 repositories/adapters에서만(R6) |
| 컨테이너 | Docker, `node:26` 계열 기반, **비루트 USER**, 원격 `ADD` 금지 | R5 |
| 배포 | **Railway**. 템플릿의 `Dockerfile`로 빌드하고, `ax-deploy`가 검사하고 `main`에 합친 뒤 올린다 | 접속 잠금(`platform/gate.mjs`)이 없으면 올리지 않는다 |

## 왜 이 기술인가
도구들은 나중에 **데스크톱 앱(Electron)의 화면과 공용 서버 하나**로 합칩니다.
- 화면은 빌드하면 파일만 남으므로 앱에 그대로 담을 수 있습니다. 화면에 서버 코드가 섞이면 그럴 수 없습니다.
- 서버는 도구마다 API 묶음 하나이므로 공용 서버의 `/api/도구이름` 아래에 붙입니다.
- 데스크톱 앱이 되어도 **DB에는 서버만 접속합니다.** 앱에 DB 주소를 넣으면 앱을 받은 모두가 DB를 열 수 있습니다.

## 버전·의존성
- 지원 중인 LTS만 쓰고 정확한 버전으로 고정합니다. `package.json` 의존성은 `^ ~ * latest git` 금지(R4), `pnpm-lock.yaml`과 `pnpm-workspace.yaml` 필수(R1).
- 같은 역할의 다른 기술(Next.js, Vue, Fastify, axios, Redux, Prisma, MySQL 드라이버 등)과 관리가 끝난 패키지(`moment`, `request`)는 쓰지 않습니다(R4). 새 패키지는 필요성·유지 상태·라이선스를 PR 설명에 적습니다.
- 설치할 때 실행되는 패키지 스크립트는 pnpm이 막습니다. 그런 패키지는 `pnpm-workspace.yaml`의 `allowBuilds`에 적어야 설치됩니다. 기본은 `false`이고, 스크립트가 없으면 동작하지 않을 때만 `true`로 둡니다.
- Node.js 버전은 개발팀이 틀에서 한꺼번에 올립니다. 도구마다 따로 바꾸지 않습니다.
- 배포 전에 `pnpm audit`를 확인하고 high 이상은 고칩니다.

## 설정·비밀·로그
- 환경 변수는 `server/config.ts`에서만 읽습니다(R6). 환경 변수 예시 파일에는 **이름만** 두고 값(비밀)은 두지 않습니다(R1·R8). 실제 값은 저장소에 올라가지 않는 내 컴퓨터의 설정 파일과 Railway 변수에만 둡니다.
- 로그는 한 줄 JSON을 권장하고, 비밀·개인정보·요청 본문 전체를 남기지 않습니다.
- 건강 검사 `GET /healthz`를 반드시 제공합니다(배포·롤백 판단에 쓰입니다). DB에 연결해 표를 만든 뒤에만 200을 주고, 그 전에는 503을 줍니다. 그래야 켜지지 않는 새 버전이 쓰던 버전을 밀어내지 않습니다.

## DB 변경(마이그레이션)
- 표 이름·타입·관계(논리 FK) 규칙은 [표준 5](05-database.md)를 따릅니다.
- 파일은 `db/migrations/`에 번호 순으로 두고 이력을 남깁니다. **호환 가능한 확장 변경을 우선**(열·표 추가)하고, 삭제·이름 변경은 추가 → 옮기기 → 제거 세 단계로 나눕니다(앱 롤백이 DB 롤백을 보장하지 않기 때문).
- 마이그레이션은 앱이 시작하거나 첫 요청을 받을 때 한 대씩 순서대로 적용합니다.

## 예외
- 다른 런타임(예: Python)은 **개발팀이 승인한 예외 템플릿**으로만 추가합니다. 승인 없이 Dockerfile 기반 이미지를 바꾸면 R5에서 막힙니다.
- 규칙을 끄거나 점검 스크립트를 고치는 방식으로 우회하지 않습니다.
