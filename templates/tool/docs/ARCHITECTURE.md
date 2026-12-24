# 구조와 경계

규칙 전문은 ax-plugin 저장소의 `standards/`에 있고, `pnpm run lint`가 확인합니다.

## 서버 (`server/`) — 표준 2, 점검 R6
| 계층 | 위치 | 할 일 | 가져올 수 있는 것 |
|---|---|---|---|
| http | `server/http` | 요청 읽기, 응답 모양 | services, domain, config |
| services | `server/services` | 업무 규칙 | repositories, adapters, domain, config |
| repositories | `server/repositories` | DB 읽기·쓰기 | domain, config |
| adapters | `server/adapters` | 외부 서비스 호출 | domain, config |
| domain | `server/domain` | 타입과 순수 규칙 | 없음 |
| 조립 | `server/app.ts` | 계층을 연결. `createApiRouter`가 이 도구의 API 묶음 | 전부 |
| 설정 | `server/config.ts` | 환경 변수를 읽는 유일한 곳 | - |

## 화면 (`web/`) — 표준 4, 점검 R9
`app → pages → widgets → features → entities → shared` (위에서 아래로만 가져옵니다. 다른 조각은 `index.ts`로만 가져옵니다.)

화면과 서버는 서로의 코드를 가져오지 않고 `/api`로만 주고받습니다.

## 데이터 (`db/migrations/`) — 표준 5, 점검 R10
| 화면 항목 | 저장 위치(표.컬럼) 또는 계산·화면 상태 | 근거 | 확실/추정 |
|---|---|---|---|
| (채우기) | | | |

## 데이터·외부 연결 (이 도구에 맞게 채우기)
- 다루는 데이터: (ax-tool.json `data_classes`와 같게)
- 외부 연결: (ax-tool.json `external_connections`와 같게)
