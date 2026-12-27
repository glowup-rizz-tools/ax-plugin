# 설치와 업데이트

이 문서는 **Claude Code** 기준입니다. Aside에서 쓴다면 [README](../README.md#quick-start)를 따릅니다.

## 준비물
| 프로그램 | 언제 필요한가 |
|---|---|
| Claude Code | 항상 |
| Python 3.8 이상 | 도구 점검·만들기·배포 |
| Node.js 26([nodejs.org](https://nodejs.org) LTS). 다른 버전으로는 도구가 설치되지 않습니다 | 도구를 실행하고 배포할 때 |
| [pnpm](https://pnpm.io/installation) 12 | 도구를 실행하고 배포할 때(Node.js를 설치한 뒤 `npm install -g --allow-scripts=pnpm pnpm@12`) |
| Git, [GitHub CLI](https://cli.github.com) | 소스를 회사 저장소에 저장할 때(Windows는 플러그인 실행에도 Git이 필요) |

없는 것이 있으면 "AX 시작" 때 Claude가 설치하거나 설치 방법을 알려 줍니다. GitHub는 저장할 때 필요합니다. **쓰던 GitHub 개인 계정의 설정(Emails)에 회사 이메일을 추가하고**(계정이 없으면 회사 이메일로 가입), 회사 메일함의 `Glowup-Rizz-Official` 메일에서 **Join**을 누른 뒤 로그인합니다. Railway와 Supabase는 부서 공통 계정으로 로그인합니다. 비밀번호는 Claude에게 알려 주지 말고 로그인 화면에 직접 입력하세요.

## 처음 설치
Claude Code에서 한 줄씩 입력하고, 끝나면 Claude Code를 다시 시작합니다.
```
/plugin marketplace add glowup-rizz-tools/ax-plugin
/plugin install ax-agent-kit@ax-agent-kit
```
다시 시작한 뒤에는 "AX 시작"이라고 말합니다.

## 이미 설치했다면 업데이트
새 버전은 **자동으로 적용되지 않습니다.**
1. `/plugin marketplace update ax-agent-kit`을 입력합니다(먼저 하지 않으면 옛 버전이 최신으로 보입니다).
2. `/plugin`에서 `ax-agent-kit`을 업데이트합니다.
3. Claude Code를 껐다 켭니다.
4. `/plugin`에서 버전이 **`26.12.1` 이상**인지 확인합니다. 연도, 월, 그달의 순번입니다. `0.`이나 `2026.`으로 시작하면 예전 버전입니다.

0.8 이하 버전은 대화 기록과 사용량을 회사 서버로 보냅니다. 0.9.0부터는 보내지 않습니다. 업데이트한 뒤 "AX 시작"이라고 하면 예전 버전이 남긴 로그인 정보와 전송 대기 파일도 지울 수 있습니다.

0.9.0에서 없어진 기능: 회사 서버 로그인, 사용량 조회, 도구 공유·보관, 스킬 보관.
