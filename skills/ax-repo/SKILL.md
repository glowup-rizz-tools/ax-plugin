---
name: ax-repo
description: 도구 저장소의 이름·담당자·구조·변경 이력 규칙을 안내하고 지키게 한다. 표준 점검(npm run lint) 실패를 고치는 것도 돕는다. "저장소 규칙", "표준 점검 실패", "OWNERS", "ax-repo"라고 하면 쓴다.
---

# ax-repo — 저장소 규칙과 표준 점검

## 규칙
- **이름**: `ax-` + 소문자·숫자·하이픈(3~43자). 레포 이름과 `ax-tool.json`의 `tool_id`는 같아야 한다.
- **담당자**: `OWNERS`에 `owner:` 한 줄 이상. 담당자가 없으면 점검을 통과하지 못한다. 공동 제작자는 `co-owner:`.
- **필수 파일**: README, OWNERS, ax-tool.json, CHANGELOG, 환경 변수 예시(이름만), Dockerfile, tsconfig, package-lock, docs/ARCHITECTURE, docs/RUNBOOK, 테스트.
- **서버 구조**: `server/http, services, repositories, adapters, domain` + `app.ts, main.ts, config.ts`. 규칙은 `standards/02-layer-boundaries.md`.
- **화면 구조**: `web/app, pages, widgets, features, entities, shared`. 규칙은 `standards/04-frontend.md`.
- **브랜치·변경 이력**: `feat/…`, `fix/…`, PR로 변경, CHANGELOG에 "무엇을·왜" 한 줄.
- **DB 구조**: 논리 FK, `bigint` 순번 ID, 단수형 표 이름 등. 규칙은 `standards/05-database.md`.

## 표준 점검(`npm run lint`)이 실패했을 때
실패 메시지의 규칙 번호로 고친다.
| 번호 | 의미 | 고치는 방법 |
|---|---|---|
| R1 | 필수 파일 없음 | 템플릿에서 해당 파일을 가져와 채운다 |
| R2 | ax-tool.json 값 비어 있음·TODO·tool_id가 레포 이름과 다름 | 템플릿을 복사한 뒤 도구 정보를 고치지 않은 경우가 대부분이다 |
| R3 | OWNERS에 담당자 없음 | `owner: <이름/이메일>` 입력 |
| R4 | 스택 위반(Node 버전, 버전 고정, strict, 표준 기술이 빠짐, 다른 기술이 섞임) | `standards/01-tech-stack.md`의 기술로 바꾸고 버전을 정확히 고정한다 |
| R5 | Dockerfile 위반(latest, 루트 실행, 원격 ADD) | node:22 계열, `USER node` |
| R6 | 계층 경계 위반 | 호출을 알맞은 계층으로 옮긴다(http → services → repositories). 환경 변수는 config에서만 |
| R7 | 테스트 없음 | `test/*.test.ts` 추가 |
| R8 | 환경 변수 실파일 커밋 | 지우고 비밀은 배포 설정값으로만 넣는다(`ax-deploy`) |
| R9 | 화면 구조 위반: 위 층 가져오기, 같은 층 다른 조각 가져오기, 조각 안쪽 파일 직접 가져오기, `api/` 밖 서버 호출, `VITE_` 아닌 환경 변수, 허용 안 된 폴더, 조각의 `index.ts` 없음 | 메시지에 나온 파일·줄을 보고 아래 층으로 내리거나 `index.ts`로 가져오게 고친다. 서버 호출은 `api/` 폴더로 옮긴다 |
| R10 | DB 구조 위반(물리 외래 키, `bigint` 순번이 아닌 ID, 시간대 없는 시각, 근사값 타입, ENUM, 파일 이름, 논리 FK 주석·인덱스 없음) | `standards/05-database.md`대로 고친다. 이미 적용한 파일은 고치지 말고 새 번호 파일을 추가한다 |

## 하지 않는 것
- 점검을 통과시키려고 점검 스크립트를 약하게 고치지 않는다(표준 위반을 가리는 것이다). 규칙이 현실과 맞지 않으면 개발팀에 예외·개정을 요청한다.
