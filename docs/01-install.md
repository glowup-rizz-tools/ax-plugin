# 1. 설치

필요한 것은 **Claude Code**와 **회사 계정**뿐입니다. GitHub 계정, 개발 도구, AWS 설정은 필요 없습니다.

## 3단계
1. **Claude Code 설치** — 이미 쓰고 있다면 최신 버전인지만 확인하세요.
2. **플러그인 추가** — Claude Code 안에서 아래 두 줄을 차례로 입력합니다.
   ```
   /plugin marketplace add glowup-rizz-tools/ax-plugin
   /plugin install ax-agent-kit@ax-agent-kit
   ```
   설치가 끝나면 Claude Code를 다시 시작합니다. `/plugin`에서 `ax-agent-kit`이 켜져 있는지 확인하세요.
3. **로그인** — Claude Code에 "AX 시작"이라고 말하면 브라우저가 열립니다. 회사 슬랙 계정으로 한 번 로그인하면 끝입니다([로그인](02-login-and-setup.md)).

## 업데이트·되돌리기
- 새 버전이 나와도 **자동으로 바뀌지 않습니다.** 아래 순서로 직접 업데이트하세요.
  1. Claude Code에서 `/plugin marketplace update ax-agent-kit` 실행(목록을 먼저 새로 고치지 않으면 "최신"으로 보입니다)
  2. `/plugin`에서 `ax-agent-kit` 업데이트
  3. Claude Code를 껐다 켜기
- 현재 **최소 버전은 0.7.3**입니다(`/plugin`에서 `ax-agent-kit`의 버전을 확인하세요). 그보다 낮으면 위 순서로 업데이트하세요. 0.7.3부터 서버가 느려도 Claude 시작·종료가 늘어지지 않고 대화 원문·사용량이 이어서 올라갑니다.
- 문제가 있으면 개발팀이 이전 버전으로 되돌립니다.

> 등록 단계에서 접근이 거부되면 [문제 해결](05-troubleshooting.md)을 보세요.
