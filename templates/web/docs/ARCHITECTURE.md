# 구조와 경계

## 화면(프론트엔드) 층 — 표준 4, 점검 R9
| 층 | 위치 | 할 일 | 가져올 수 있는 것 |
|---|---|---|---|
| views | `src/views/<화면>` | 화면 한 장 | widgets, features, entities, shared |
| widgets | `src/widgets/<묶음>` | 여러 조각을 묶은 덩어리 | features, entities, shared |
| features | `src/features/<행동>` | 사용자 행동 하나 | entities, shared |
| entities | `src/entities/<대상>` | 업무 대상의 표시·조회 | shared |
| shared | `src/shared/{api,config,ui,lib}` | 어디서나 쓰는 것 | shared 안에서만 |
| 라우팅 | `app/` | Next.js 라우트 연결(30줄 이하) | `@/views/<화면>` (서버 라우트는 `@/ui`, `@/app`) |

각 조각은 `ui/`(화면), `model/`(상태·규칙), `api/`(서버 호출), `lib/`(작은 도우미) 구역을 필요한 만큼만 둡니다. 다른 조각은 조각의 `index.ts`로만 가져옵니다.

## 서버 층 — 표준 2, 점검 R6
`ui → services → repositories → domain` (서버 코드는 화면 코드를 가져오지 않고, 화면 코드는 서버 코드를 가져오지 않습니다. 화면은 `/api/...` 로만 서버와 이야기합니다.)

| 계층 | 위치 | 할 일 |
|---|---|---|
| ui | `src/ui` | HTTP 입출력(요청 검증, 응답 모양) |
| services | `src/services` | 업무 규칙 |
| repositories | `src/repositories` | 데이터 접근(DB) |
| adapters | `src/adapters` | 외부 서비스 호출 |
| domain | `src/domain` | 타입과 순수 규칙 |
| 조립 | `src/app.ts` | 서버 계층을 연결(요청 때 한 번 만든다) |
| 설정 | `src/config.ts` | **서버 환경 변수를 읽는 유일한 곳** |

## 절대 규칙
- 화면 코드는 위 층을 가져오지 않고, 같은 층의 다른 조각을 가져오지 않으며, 조각 안쪽 파일을 직접 가져오지 않는다.
- `fetch`는 `api/` 구역에서만. 화면에서 읽는 환경 변수는 `NEXT_PUBLIC_`뿐이고 `src/shared/config`에서만 읽는다.
- DB·외부 SDK는 repositories/adapters에서만. `process.env`(서버)는 `src/config.ts`에서만.
- 화면에서 Supabase를 직접 부르지 않고 서버의 저장소 계층을 거친다. 표 구조는 표준 5(점검 R10)를 따른다.

## 데이터·외부 연결 (이 도구에 맞게 채우기)
- 다루는 데이터: (ax-tool.json `data_classes`와 같게)
- 외부 연결: (ax-tool.json `external_connections`와 같게)
