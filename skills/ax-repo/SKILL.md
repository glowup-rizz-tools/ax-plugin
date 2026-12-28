---
name: ax-repo
description: 도구 저장소의 이름·담당자·구조·변경 이력 규칙을 안내하고 지키게 한다. 표준 점검(pnpm run lint) 실패를 고치는 것도 돕는다. "저장소 규칙", "표준 점검 실패", "OWNERS", "ax-repo"라고 하면 쓴다.
---

# ax-repo — 저장소 규칙과 표준 점검

먼저 이 파일에서 한 단계 위 폴더의 `COMMON.md`를 읽고 따른다. 직원에게 하는 말은 그 문서의 1번대로 바꾼다.
Aside에서는 터미널 명령마다 맨 앞에 `. "<이 파일에서 두 단계 위 폴더>/scripts/env.sh" && `를 붙인다. 플러그인 위치와 설치한 프로그램(gh, railway, pnpm)을 찾아 준다.

## 규칙
- **이름**: `ax-` + 소문자·숫자·하이픈(3~43자). 레포 이름과 `ax-tool.json`의 `tool_id`는 같아야 한다.
- **담당자**: `OWNERS`에 `owner:` 한 줄 이상. 담당자가 없으면 점검을 통과하지 못한다. 공동 제작자는 `co-owner:`.
- **필수 파일**: README, OWNERS, ax-tool.json, CHANGELOG, 환경 변수 예시(이름만), Dockerfile, tsconfig, pnpm-lock, pnpm-workspace, docs/ARCHITECTURE, docs/RUNBOOK, 테스트.
- **서버 구조**: `server/http, services, repositories, adapters, domain` + `app.ts, main.ts, config.ts`. 규칙은 `standards/02-layer-boundaries.md`.
- **화면 구조**: `web/app, pages, widgets, features, entities, shared`. 규칙은 `standards/04-frontend.md`.
- **브랜치·변경 이력**: `feat/…`, `fix/…`, PR로 변경, CHANGELOG에 "무엇을·왜" 한 줄.
- **DB 구조**: 논리 FK, `bigint` 순번 ID, 단수형 표 이름 등. 규칙은 `standards/05-database.md`.

## 표준 점검(`pnpm run lint`)이 실패했을 때
실패 메시지의 규칙 번호로 고친다.
| 번호 | 의미 | 고치는 방법 |
|---|---|---|
| R1 | 필수 파일 없음, npm이나 yarn의 잠금 파일이 남아 있음, "아직 옮기지 않은 기능"이 있음 | 옮기지 않은 기능은 `ax-convert`로 이어서 옮긴다(표의 상태만 바꾸지 않는다). 필수 파일은 템플릿에서 해당 파일을 가져와 채운다. 잠금 파일은 아래 "예전 틀을 새 틀에 맞추기"대로 한다 |
| R2 | ax-tool.json 값 비어 있음·TODO·tool_id가 레포 이름과 다름 | 템플릿을 복사한 뒤 도구 정보를 고치지 않은 경우가 대부분이다 |
| R3 | OWNERS에 담당자 없음 | `owner: <이름/이메일>` 입력 |
| R4 | 스택 위반(Node 26, pnpm 12, TypeScript 7, 버전 고정, strict, 표준 기술이 빠짐, 다른 기술이 섞임, `server/`와 `web/`의 `.js` 파일, `@ts-nocheck`) | `standards/01-tech-stack.md`의 기술로 바꾸고 버전을 정확히 고정한다 |
| R5 | Dockerfile 위반(latest, 루트 실행, npm 설치, 원격 ADD) | 템플릿의 `Dockerfile`을 그대로 가져온다 |
| R6 | 계층 경계 위반 | 호출을 알맞은 계층으로 옮긴다(http → services → repositories). 환경 변수는 config에서만 |
| R7 | 테스트 없음, 시험하지 않은 화면(`web/pages`)이나 API 주소가 있음 | 화면은 그려 보는 시험, API는 서버를 띄워 부르는 시험을 `test/`에 더한다. 주소만 적어 통과시키지 않고 저장한 값과 실패까지 확인한다 |
| R8 | 환경 변수 실파일 커밋 | 지우고 비밀은 배포 설정값으로만 넣는다(`ax-deploy`) |
| R9 | 화면 구조 위반: 위 층 가져오기, 같은 층 다른 조각 가져오기, 조각 안쪽 파일 직접 가져오기, `api/` 밖 서버 호출, `VITE_` 아닌 환경 변수, 허용 안 된 폴더, 조각의 `index.ts` 없음, **옛 화면을 그대로 넣음** | 메시지에 나온 파일·줄을 보고 아래 층으로 내리거나 `index.ts`로 가져오게 고친다. 서버 호출은 `api/` 폴더로 옮긴다. 옛 화면은 `ax-convert`대로 React로 다시 만든다 |
| R10 | DB 구조 위반(물리 외래 키, `bigint` 순번이 아닌 ID, 시간대 없는 시각, 근사값 타입, ENUM, 파일 이름, 논리 FK 주석·인덱스 없음, 이름과 값만 있는 표) | `standards/05-database.md`대로 고친다. 이미 적용한 파일은 고치지 말고 새 번호 파일을 추가한다. 이름과 값만 있는 표는 업무 대상별 표로 자료를 옮긴 뒤 새 번호 파일에서 `DROP TABLE` 한다 |

## 예전 틀을 새 틀에 맞추기(Node 26, pnpm 12, TypeScript 7)
0.9.4 이하 틀로 만든 도구는 R1, R4, R5가 함께 나온다. 도구 안의 점검 스크립트도 옛것이라 `pnpm run lint`는 통과할 수 있으니 `ax-tool.py check <폴더>`의 결과를 본다. 직원에게 묻지 않고 도구 폴더에서 한 번에 바꾼다.
1. `ax-deploy`의 "준비: Node.js와 pnpm" 1번대로 Node.js 26과 pnpm 12를 준비한다. 폴더를 복사해 백업한다. 템플릿(`${CLAUDE_PLUGIN_ROOT}/templates/tool/`)에서 `Dockerfile`, `pnpm-workspace.yaml`, `scripts/check-standards.mjs`, `test/standards.test.ts`를 가져온다. 점검 스크립트와 그 테스트는 짝이라 하나만 바꾸면 테스트가 실패한다.
2. `package.json`의 `packageManager`, `engines`, `devEngines`와 `typescript`, `@types/node` 버전을 템플릿과 같게 한다. `ax-tool.json`의 `stack.node`와 `stack.typescript`도 맞춘다.
3. `pnpm import`로 지금 쓰는 버전을 그대로 `pnpm-lock.yaml`에 옮긴다. 그 뒤에 `package-lock.json`과 `node_modules`를 지운다.
4. `pnpm install`, `pnpm run typecheck`, `pnpm run lint`, `pnpm test`, `pnpm run build`가 모두 통과하는지 본다.
   - `Cannot find module`: 다른 패키지에 딸려 온 것을 쓰고 있었다. `package.json`에 직접 넣는다.
   - tsconfig 오류: 템플릿의 `tsconfig.json`과 비교한다. TypeScript 7에서 `baseUrl`과 `moduleResolution: node`가 없어졌다.
5. 도구의 `README.md`, `docs/ARCHITECTURE.md`, `docs/RUNBOOK.md`에 적힌 `npm` 명령을 `pnpm`으로 바꾸고 `CHANGELOG.md`에 한 줄 남긴다.

## 설치가 막혔을 때(`pnpm install`)
| 안내 | 할 일 |
|---|---|
| `ERR_PNPM_IGNORED_BUILDS` | 패키지가 설치 스크립트를 실행하려고 한 것이다. 이름을 `pnpm-workspace.yaml`의 `allowBuilds`에 `false`로 적고, 그 기능이 동작하지 않을 때만 `true`로 바꾼다 |
| `ERR_PNPM_OUTDATED_LOCKFILE` | `package.json`만 바뀌었다. `pnpm install`을 실행해 `pnpm-lock.yaml`을 맞춘다 |
| `ERR_PNPM_BAD_RUNTIME_VERSION` | Node.js가 26이 아니다. https://nodejs.org 에서 26(LTS)을 설치하게 한다. 안내에 나오는 `runtimeOnFail`로 검사를 끄지 않는다 |
| `packages field missing or empty` | pnpm이 오래됐다. `ax-deploy`의 "준비: Node.js와 pnpm" 1번대로 12를 설치한다 |

## 하지 않는 것
- 점검을 통과시키려고 점검 스크립트를 약하게 고치지 않는다(표준 위반을 가리는 것이다). 규칙이 현실과 맞지 않으면 `COMMON.md` 4번대로 개발팀에 예외·개정을 요청한다.
