---
name: ax-operate
description: 내 사용량과 원문 수집 상태를 확인하고 수집이 어떻게 되는지 안내한다. "내 사용량", "수집 확인", "ax-operate"라고 하면 쓴다.
---

# ax-operate
- 사용량 조회: `curl -s -H "Authorization: Bearer $(bash "${CLAUDE_PLUGIN_ROOT}/scripts/run-py.sh" ax-login.py --token)" "${AX_API_URL:-<config.json의 api_url>}/usage"`(로그인이 안 되어 있으면 `ax-login` 스킬의 절차로 바로 로그인을 실행) 결과를 한국어 표로 요약한다(모델별 토큰, 비용, `sessions_missing_transcript`가 있으면 원문 누락 후보로 알린다). 비용(`cost_usd`)은 아직 계산하지 않아 0이므로 "비용은 아직 계산하지 않는다"고 알린다.
- 사용량과 원문은 이 플러그인의 SessionEnd 훅이 **세션이 끝날 때 자동으로** 보낸다. 로그인만 되어 있으면 되고 따로 설정할 것은 없다. OTel 환경 변수는 필요 없다(켜도 되지만 선택 사항이며, 안내하거나 값을 대신 입력하지 않는다).
- 사용량에는 토큰 수, 모델, 요청 번호, 시각, 세션 번호만 들어가고 **대화 내용·도구 입력/출력·파일 경로는 들어가지 않는다**고 안내한다. 같은 세션을 다시 보내도 서버가 중복을 걸러 합계는 늘지 않는다.
- 실패하면 ~/.ax/queue에 쌓았다가 다음 세션 시작 때 재전송한다.
- 사용량이 0이면: 답을 한 번 받은 뒤 1분쯤 지나 다시 조회하게 하고(0.3.0은 세션 종료 때만 쌓임), 로그인 상태와 플러그인 버전(0.3.1 이상)을 확인하게 한다. 마켓 목록이 옛것이면 `/plugin marketplace update ax-agent-kit` 후 업데이트한다(`docs/05-troubleshooting.md`).
- 원문은 본인, 같은 부서 팀장, 사유를 남긴 감사 담당만 열람할 수 있고 열람은 모두 기록된다고 안내한다.
