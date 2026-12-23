---
name: ax-deploy
description: 도구를 Railway(앱)와 Supabase(PostgreSQL 데이터)에 연결하고 배포해 접속 링크를 만든다. 가입과 로그인 안내부터 실제 연결 확인까지 돕는다. "배포해 줘", "레일웨이 연결", "슈퍼베이스 연결", "링크 만들어 줘", "올려 줘", "ax-deploy"라고 하면 쓴다.
---

# ax-deploy — Supabase 연결 → Railway 배포 → 확인

직원이 직접 할 일은 **가입·로그인, 비밀번호 입력, 요금제 선택**뿐이다. 나머지는 Claude가 실행한다.
명령: `bash "${CLAUDE_PLUGIN_ROOT}/scripts/run-py.sh" ax-tool.py <명령>` (아래에서는 `ax-tool`로 줄여 쓴다)

## 지킬 것
- DB 주소, 비밀번호, 토큰을 **대화에 붙여 넣게 하지 않는다.** 직원이 `.env.local` 파일에 직접 넣는다. Claude는 이 파일을 열거나 출력하지 않고 `ax-tool env-check`로만 확인한다. 직원이 대화에 붙여 넣었다면 비밀번호를 새로 바꾸게 한다.
- `railway variable list`를 직접 실행하지 않는다(값이 화면에 나온다).
- 새 프로젝트를 만들거나 유료로 바뀔 수 있는 일은 이름과 비용을 알리고 확인받은 뒤 한다. 결제 정보는 직원이 직접 입력한다.
- 이미 있는 프로젝트, 서비스, 표를 지우거나 덮어쓰지 않는다.

## 0. 올려도 되는 도구인가
`ax-tool check <폴더>`를 실행한다. "전환 필요"나 "일부 고쳐야 함"이면 먼저 `ax-convert`로 간다. 접속 잠금이 없는 도구는 누구나 열 수 있게 되므로 `ax-tool deploy`가 거부한다.

## 1. 준비(이 컴퓨터에 한 번만)
1. `node --version`이 22.18 이상인지 본다. 없으면 https://nodejs.org 에서 LTS를 설치하게 한다.
2. `railway --version`. 없으면 설치해도 되는지 묻고 `npm install -g @railway/cli`를 실행한다.
3. `railway whoami`. 로그인이 안 돼 있으면 `railway login`을 실행하고 브라우저에서 직원이 가입·로그인하게 한다. **회사 이메일**을 쓰게 한다. 회사 작업 공간(workspace)이 있으면 그곳을 쓴다.

## 2. Supabase 만들기(직원 화면에서)
이미 쓰는 Supabase 프로젝트가 있으면 새로 만들지 말고 그것을 쓸지 묻는다. 도구마다 저장 구역(스키마)이 나뉘므로 한 프로젝트를 여러 도구가 함께 써도 표가 섞이지 않는다. 다만 DB 비밀번호를 함께 쓰므로, 민감한 데이터를 다루는 도구는 따로 만든다.
1. https://supabase.com/dashboard 를 열어 회사 이메일로 로그인하게 한다.
2. **New project**: 이름은 도구 이름, 지역은 **Seoul (ap-northeast-2)**. DB 비밀번호는 직원이 정해 비밀번호 관리 앱에 저장한다(글자와 숫자로만 24자 이상).
3. 외부 공개 기능 끄기: **Integrations → Data API**에서 **Enable Data API**를 끈다. 우리 도구는 서버에서만 DB에 접속하므로 필요 없다. 이 기능을 쓰는 다른 도구와 프로젝트를 함께 쓰면 끄지 않는다(표는 기본으로 공개되지 않는 별도 스키마에 만들어진다).
4. 무료 요금제는 활성 프로젝트가 2개까지이고, 1주일 쓰지 않으면 멈추며, 자동 백업이 없다. **업무에 계속 쓰는 도구는 유료 요금제가 필요하다**고 알리고, 비용은 담당자에게 확인하게 한다. 요금과 한도는 바뀔 수 있으니 https://supabase.com/pricing 과 https://railway.com/pricing 에서 다시 확인한다.

## 3. 설정 파일 채우기
1. `ax-tool env-init <폴더>`: `.env.local`을 만들고 접속 비밀번호를 자동으로 넣는다.
2. Supabase 화면 위쪽 **Connect**를 누르고 **Session pooler** 주소를 복사하게 한다(포트가 **5432**. Direct와 6543 주소는 쓰지 않는다).
3. `.env.local`을 편집기로 열어 주고(Mac은 `open -e <파일>`, Windows는 `notepad <파일>`), `DATABASE_URL=` 뒤에 주소를 붙여 넣고 `[YOUR-PASSWORD]`를 DB 비밀번호로 바꿔 저장하게 한다. 비밀번호에 `@ # / ? : %` 같은 문자가 있으면 주소가 깨진다.
4. `ax-tool env-check <폴더>`가 통과하면 폴더에서 `npm ci`와 `npm run db:check`를 실행한다. **"연결 성공"이 나와야 다음으로 간다.**

## 4. Railway에 올리기(도구 폴더 안에서)
1. `railway status`로 이미 연결된 프로젝트가 있는지 본다. 배포한 적이 있다면 `railway link`로 그 프로젝트에 연결한다.
2. 처음이면 확인받은 뒤 `railway init --name <도구 이름>`, 이어서 `railway add --service <도구 이름>`. 작업 공간이 여러 개면 `init`에 `--workspace <이름>`을 붙인다.
3. `ax-tool env-push <폴더> --service <도구 이름>`: 설정값을 Railway에 넣는다(값은 출력하지 않는다).
4. `ax-tool deploy <폴더> --service <도구 이름>`: 표준 점검을 하고 올린 뒤 끝날 때까지 기다린다. 몇 분 걸린다고 미리 알리고, 시간 제한이 짧으면 백그라운드로 실행한다.
5. 실패하면 `railway logs --build --service <이름>`과 `railway logs --service <이름>`을 보고 고친 뒤 4번을 다시 한다. 쓰던 버전이 있으면 그대로 열린다고 알린다.

## 5. 주소 만들고 확인
1. `railway domain --service <도구 이름> --port 3000`으로 주소를 만든다(이미 있으면 그대로 쓴다).
2. `ax-tool verify <폴더> --url <https 주소>`: 켜져 있음, 비밀번호 없이는 막힘, 비밀번호로 열림을 확인한다. 셋 다 확인돼야 한다. 주소를 만든 직후에는 1~2분 뒤 다시 해 본다.
3. 실제 저장 확인: 직원이 주소를 열어(사용자 이름에 회사 이메일, 비밀번호에 `.env.local`의 `TOOL_PASSWORD`) 시험 데이터 한 건을 저장하게 한다. `npm run db:check`에서 그 표의 행 수가 늘었는지 본다. **이것까지 확인해야 "연결됐다"고 말한다.**

## 6. 마무리
- `docs/RUNBOOK.md`에 주소, Railway 프로젝트·서비스 이름, Supabase 프로젝트 이름을 적는다(비밀값은 적지 않는다).
- 동료에게는 주소와 접속 비밀번호를 따로 전하게 한다. 특정 사람만 쓰게 하려면 `.env.local`의 `TOOL_ALLOWED_EMAILS`에 이메일을 적고 `env-push`와 `deploy`를 다시 한다.
- 입력한 이메일은 본인 확인이 아니다. 비밀번호를 아는 사람은 다른 이메일을 적을 수 있다. 사람마다 권한이 달라야 하면 개발팀과 상의한다.
- 다음부터는 코드를 고친 뒤 4단계의 `deploy`만 다시 하면 된다.

## 자주 막히는 곳
| 증상 | 해결 |
|---|---|
| `db:check`가 비밀번호 오류 | DB 비밀번호를 Supabase 설정에서 새로 정하고 주소를 다시 넣는다. 같은 프로젝트를 쓰는 다른 도구의 주소도 함께 바꿔야 한다 |
| 주소를 찾을 수 없음 | Supabase 프로젝트가 멈췄는지 확인하고 다시 켠다 |
| 열면 "접속 비밀번호가 설정되지 않아 닫혀 있습니다" | `env-push` 뒤 `deploy`를 다시 한다 |
| 502 또는 "시작하는 중입니다"가 계속됨 | `railway logs`를 본다. 주소의 포트가 3000인지 확인한다 |
| 저장이 안 되고 서버 오류가 남 | `DATABASE_URL`이 Railway에 들어갔는지 `env-push`를 다시 한다. 배포된 앱은 DB 주소가 없으면 저장하지 않는다 |
