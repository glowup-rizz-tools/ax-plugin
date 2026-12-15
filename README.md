# AX 공통 플랫폼 — 직원용 시작 페이지 (플러그인 v0.8.0, 시험 단계)

이 저장소는 **모든 팀이 보는 허브**입니다. 회사 스킬 플러그인을 여기서 받고, 사용법도 여기서 봅니다.
각 부서가 업무에 필요한 도구를 직접 만들고, 개발팀은 로그인·저장소·배포·사용 기록·비용 통제를 공통으로 제공합니다.

> **상태: 시험 단계(플러그인 v0.8.0).** 사용 대상은 초기 참여자입니다. 시험 환경에서만 동작하며, 운영 개통 전입니다.

## 무엇을 할 수 있나
| 하고 싶은 일 | 어떻게 | 문서 |
|---|---|---|
| 플러그인 설치 | `/plugin marketplace add glowup-rizz-tools/ax-plugin` → `/plugin install ax-agent-kit@ax-agent-kit` | [설치](docs/01-install.md) |
| 로그인 | 회사 슬랙 계정으로 한 번 로그인 | [로그인과 설정](docs/02-login-and-setup.md) |
| 도구 만들고 배포 | `ax-create`, `ax-deploy` | [도구 만들기와 배포](docs/03-create-and-deploy.md) |
| 내 사용량·수집 상태 | `ax-operate` | [사용량과 원문 수집 안내](docs/04-usage-and-records.md) |
| 도구 보관·공유·수정 권한 | `ax-archive`(목록, 보관, 보관 해제), `ax-share`(사용 권한·수정 권한) | [도구 만들기와 배포](docs/03-create-and-deploy.md), [한도와 운영 안내](docs/06-limits-and-operations.md) |
| 내 스킬 보관·공유 | `ax-skill`(올리기, 사용·수정 권한 나누기, 받기) | [스킬 보관과 공유](docs/08-skills.md) |
| **처음 시작(이 글을 Claude Code에 붙여 넣기)** | 설치·로그인·원하는 일까지 Claude가 이어서 진행 | [시작하기](docs/00-start.md) |
| Aside 처음 연결 | `ax-aside`(점검, 등록, 안전 수칙. 컴퓨터 사용은 보류) | [Aside 연결](docs/09-aside.md) |
| 스킬 서버 API 규격(개발팀용) | `ax-skill`이 서버에 기대하는 호출·권한·점검 | [스킬 서버 API](docs/10-skill-server-api.md) |
| 원문 수집 동의·고지 초안 | 법무 검토 전 초안(확정 아님) | [동의·고지 초안](docs/11-consent-draft.md) |
| 현재 상태·확인 범위(개발팀용) | 운영에 반영된 것, 확인한 것, 아직 확인하지 못한 것 | [현재 상태와 확인 범위](docs/12-status.md) |
| Premiere 연결 전 준비 | `ax-premiere`(설치·버전 점검, 연결 방법 안내) | [Premiere 연결](docs/13-premiere.md) |
| 막혔을 때 | 증상별 해결 | [문제 해결](docs/05-troubleshooting.md) |
| 한도·업데이트·점검 때 영향 | 알아 둘 제한과 운영 안내 | [한도와 운영 안내](docs/06-limits-and-operations.md) |
| 개발팀 표준 | 스택·계층·인계 규칙 | [standards/](standards/) |
| 시험 참여(실무자용) | 설치 한 줄 → 로그인 → 도구 만들기·배포 | [시험 참여 안내](docs/07-test-guide.md) |

## 스킬
`ax-start`(시작·로그인 확인) · `ax-login`(회사 로그인) · `ax-design`(기능 정의·설계 질문) · `ax-create`(새 도구 만들기) · `ax-repo`(저장소 규칙·표준 점검) · `ax-deploy`(배포 요청 → 링크) · `ax-share`(동료와 도구 공유·수정 권한) · `ax-archive`(도구 보관·해제) · `ax-skill`(내 스킬 보관·공유) · `ax-aside`(Aside MCP 처음 연결) · `ax-operate`(사용량 조회·수집 설정) · `ax-handover`(인계·보관)
후속 예정: ax-data, ax-test, ax-connect.

## 개발팀 표준(모든 도구 공통, CI가 자동 점검)
| 문서 | 내용 |
|---|---|
| [기술 스택 규칙](standards/01-tech-stack.md) | TypeScript, Node LTS, PostgreSQL, S3, Docker, 버전 고정, 설정·비밀·로그, DB 변경 |
| [계층 경계 규칙](standards/02-layer-boundaries.md) | ui → services → repositories → domain, 금지 규칙, 데이터 접근 원칙 |
| [인계 가능한 구조](standards/03-handover-ready.md) | 필수 파일, 담당자, 인계·보관 절차 |
| [화면(프론트엔드) 구조](standards/04-frontend.md) | 화면이 있는 도구만: Next.js, 화면 폴더의 층과 가져오기 규칙(FSD 최소판), 서버 호출·환경 변수 규칙 |

도구가 개발팀으로 넘어와도 코드 구조 때문에 막히지 않게 하는 최소 규칙입니다. 위반하면 CI의 표준 점검(R1~R8, 화면이 있는 도구는 R9까지)이 실패해 배포되지 않습니다.

## 꼭 알아 둘 것
- 스킬은 **안내 수단**입니다. 권한·비용·배포 제한은 서버가 집행합니다. 스킬을 고쳐도 회사 권한은 늘어나지 않습니다.
- 새 도구는 **만든 사람만** 쓸 수 있습니다. 공유해도 데이터 권한은 **쓰는 사람 본인 기준**입니다.
- 관리되는 Claude Code에서의 작업 **대화 원문과 사용량이 회사 기록 저장소에 보관**됩니다(1년). 열람 범위와 기록은 [안내](docs/04-usage-and-records.md)를 읽어 주세요.
- **Aside 안에서 직접 한 대화는 기록되지 않습니다.** Claude에서 시킨 Aside 작업의 글자(요청·실행한 명령·받은 결과·답변)만 기록되고, 화면 이미지(스크린샷)는 저장되지 않습니다. 컴퓨터 사용(`--computer-use`)은 회사 방침이 정해지기 전까지 보류이고. 자세한 내용은 [Aside 연결](docs/09-aside.md).
- 내가 만든 스킬은 세션이 끝날 때 **자동으로 회사 서버에 보관**됩니다(`ax-skill`로 올리지 않아도). 비밀정보가 걸리면 본문은 올리지 않습니다. [스킬 보관과 공유](docs/08-skills.md)
- 비밀번호·API 키·토큰을 대화나 레포에 붙여 넣지 마세요. 발견되면 키를 교체하고 해당 기록을 가립니다.
