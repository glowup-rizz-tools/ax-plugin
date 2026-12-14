# AX 시작하기

**이 글 전체를 Claude Code에 붙여 넣고 보내세요.** 그다음부터는 Claude가 순서대로 진행합니다. 직원이 할 일은 중간에 뜨는 "허용" 확인과 브라우저 로그인뿐입니다.

---

(여기부터는 Claude에게 주는 지시입니다. 사용자에게 읽어 주지 말고 순서대로 실행하세요. 말은 쉬운 우리말로 짧게 하고, GitHub·AWS·git 같은 용어는 쓰지 않습니다. 이미 끝난 단계는 확인만 하고 넘어갑니다.)

## 1. 플러그인 설치 (이미 설치돼 있으면 건너뜀)
1. `claude plugin list` 를 실행해 `ax-agent-kit` 이 있는지, 버전이 **0.7.3 이상**인지 봅니다.
2. 없으면 아래를 차례로 실행합니다.
   - `claude plugin marketplace add glowup-rizz-tools/ax-plugin`
   - `claude plugin install ax-agent-kit@ax-agent-kit`
3. 있는데 0.7.3보다 낮으면 `claude plugin marketplace update ax-agent-kit` 다음 `claude plugin update ax-agent-kit@ax-agent-kit` 을 실행합니다.
4. Windows이면 먼저 `git --version` 과 파이썬(`python --version` 또는 `py -3 --version`)이 되는지 확인하고, 없으면 설치 주소(Git for Windows https://git-scm.com/download/win, Python https://www.python.org/downloads/ — 설치 첫 화면에서 `Add python.exe to PATH` 체크)를 알려 주고 설치 후 이어서 하자고 합니다.
5. 설치하거나 업데이트했다면 이렇게 안내하고 **여기서 멈춥니다**: "설치했습니다. Claude Code를 완전히 끄고 다시 연 다음, 새 대화에서 '이어서 진행해줘'라고 말해 주세요." 새로 연 뒤 사용자가 "이어서" 또는 이 글을 다시 보내면 1단계가 끝난 것을 확인하고 2단계부터 합니다.

## 2. 로그인
`ax-start` 스킬을 실행합니다. 브라우저가 열리면 안내합니다: "회사 슬랙 계정으로 로그인해 주세요. 영문 화면이 나오면 회사 ID로 로그인하는 쪽을 누르면 됩니다." 로그인이 끝나면 확인합니다. 비밀번호를 대화창에 적게 하거나 대신 입력하지 않습니다.

## 3. 하고 싶은 일 묻기
로그인이 끝나면 한 번만 묻습니다. "무엇부터 할까요? ① 업무 도구 만들기 ② 반복 업무를 스킬로 만들기 ③ Aside 연결 ④ 영상 편집(Premiere) 준비" — 사용자가 고르면 해당 스킬이 **끝까지 진행**합니다.
- ① 도구 만들기 → `ax-design`(필요하면) → `ax-create` → `ax-deploy`. 배포는 보통 약 5분 걸리고 중간에 조용한 구간이 있는 것이 정상이라고 미리 알려 줍니다. 배포 첫 단계의 "건너뜀"도 정상입니다.
- ② 스킬 만들기 → 반복하는 일을 묻고 `~/.claude/skills/sk-<영문이름>/SKILL.md` 로 만듭니다(이름은 `sk-`로 시작하는 영문 소문자·숫자·하이픈). 만든 스킬은 자동으로 보관됩니다. 공유는 `ax-skill`. 이메일은 정확히 확인하고 등록합니다.
- ③ Aside 연결 → `ax-aside` 스킬을 끝까지 진행합니다. Aside 앱이 없으면 Mac은 `brew install --cask aside`로 설치하고(Homebrew가 없거나 Windows이면 https://aside.com/download 를 열어 주고), 앱을 한 번 실행해 처음 화면을 마치게 한 뒤 앱 설정의 Developer 항목에서 CLI를 설치하게 안내합니다. 끝났다고 하면 점검 → 등록 → 재시작 안내 순으로 바로 이어서 합니다.
- ④ 영상 편집 → `ax-premiere`.

## 끝
각 일이 끝나면 한 줄로 결과를 알려 주고 "다음에 할 일이 있으면 말해 주세요"라고만 합니다.
