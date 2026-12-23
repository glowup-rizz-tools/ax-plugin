# 구조와 계층 경계

| 계층 | 위치 | 할 일 | 가져올 수 있는 것 |
|---|---|---|---|
| ui | `src/ui` | HTTP 입출력(요청 검증, 응답 모양) | services, domain, config |
| services | `src/services` | 업무 규칙 | repositories, adapters, domain, config |
| repositories | `src/repositories` | 데이터 접근(DB) | domain, config |
| adapters | `src/adapters` | 외부 서비스 호출 | domain, config |
| domain | `src/domain` | 타입과 순수 규칙 | 없음 |
| 조립 | `src/app.ts`, `src/server.ts` | 계층을 연결 | 전부 |
| 설정 | `src/config.ts` | **환경 변수를 읽는 유일한 곳** | - |

## 절대 규칙
- ui는 repositories·DB 라이브러리를 직접 가져오지 않는다.
- 다른 계층은 ui를 가져오지 않는다.
- DB·외부 SDK는 repositories/adapters에서만 쓴다. 외부 호출(fetch)도 adapters/repositories에서만.
- `process.env`는 `src/config.ts`에서만.
- 화면에서 Supabase를 직접 부르지 않고 서버의 저장소 계층을 거친다. 표 구조는 표준 5(점검 R10)를 따른다.

## 데이터·외부 연결 (이 도구에 맞게 채우기)
- 다루는 데이터: (ax-tool.json `data_classes`와 같게)
- 외부 연결: (ax-tool.json `external_connections`와 같게)
