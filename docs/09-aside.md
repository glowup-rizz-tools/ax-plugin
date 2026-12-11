# Aside MCP 처음 연결
Claude로 일하되 브라우저·앱 조작은 Aside로 하게 하는 설정을 돕는다(`ax-aside`). 회사 로그인은 필요 없고, 회사 서버와 통신하지 않는다.

## 명령
`bash "$CLAUDE_PLUGIN_ROOT/scripts/run-py.sh" ax-aside.py <명령>`
| 명령 | 하는 일 |
|---|---|
| `check` | 점검만 한다. Aside CLI, Claude Code·데스크톱 앱 등록 여부, Aside 설정을 보여 준다 |
| `register [--computer-use] [--desktop-app]` | Claude Code에 Aside MCP를 등록한다. 옵션으로 컴퓨터 사용용 항목, 데스크톱 앱 설정에도 등록 |
| `save-sessions on\|off` | Aside 작업 목록에 CLI 작업 표시 켜기·끄기 |
| `guard` | 사용 전 안전 수칙 출력 |

## 안전 장치
- 설정 파일을 고치기 전에 `.ax-backup`으로 복사하고, 임시 파일에 쓴 뒤 바꿔 끼운다.
- 이미 같은 이름의 다른 설정이 있으면 덮어쓰지 않는다. 설정 파일이 깨져 있으면 건드리지 않는다.
- 컴퓨터 사용·맥락 인식 설정과 앱 접근 허용은 **켜 주지 않는다.** 사람이 직접 한다. 허용 창에서는 '이 작업만 허용'을 고르고 '항상 허용'은 금지.
- 컴퓨터 사용용 항목은 `--computer-use`를 붙일 때만 등록한다.

## 시험 상태
`test/test_aside.py`(9개): 가짜 aside와 임시 설정 파일로 확인했다. 진짜 설정 파일은 쓰지 않았다. 점검만 하는 `check`는 이 컴퓨터에서 실제 실행했다.
확인하지 못한 것: Windows·리눅스 경로, 등록 직후 Claude가 Aside 도구를 실제로 불러오는지(새 세션 필요), Aside 신규 버전에서 `settings` 출력 형식이 바뀌는 경우.
