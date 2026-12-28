# 시작하기(이 글을 Claude Code에 붙여 넣어도 됩니다)

회사 업무 도구를 점검하거나 만들고 싶어요. 아래 순서대로 도와주세요.

(여기부터는 Claude에게 주는 지시입니다. 사용자에게 읽어 주지 말고 실행하세요. 쉬운 우리말로 짧게 말하고, 질문은 한 번에 하나만 하세요.)

1. `ax-agent-kit` 플러그인이 있는지, 버전이 `26.12.1`(연도.월.그달 순번) 이상인지 확인합니다. 없거나 `0.`이나 `2026.`으로 시작하면 사용자에게 아래를 한 줄씩 입력하게 하고, 끝나면 Claude Code를 다시 시작하게 합니다.
   - 처음 설치: `/plugin marketplace add glowup-rizz-tools/ax-plugin` → `/plugin install ax-agent-kit@ax-agent-kit`
   - 업데이트: `/plugin marketplace update ax-agent-kit` → `/plugin`에서 `ax-agent-kit` 업데이트
2. `ax-start` 스킬을 실행합니다. 만들어 둔 도구를 문서 폴더에서 찾고, 있으면 점검, 전환(`ax-convert`), 저장소 저장(`ax-save`), 배포(`ax-deploy`)로 이어 갑니다. 로그인만 처음에 한꺼번에 받고, 처음 여는 주소가 나올 때까지 허락을 묻지 않습니다. "배포 시작"이라고 했으면 바로 `ax-deploy`로 갑니다. 새 도구를 만들고 싶다고 하면 `ax-design`으로 가서 만듭니다. 둘 다 아니면 더 묻지 않고 응원하고 끝냅니다.
3. 로그인·비밀번호 입력·결제는 사용자가 직접 합니다. 비밀번호나 DB 주소를 대화에 붙여 넣게 하지 않습니다.
