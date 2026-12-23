# 운영 안내 (인계 때 이 문서만 봐도 운영할 수 있게)

- 건강 검사: `GET /healthz` → `{"ok":true,...}` (앞단 게이트가 비밀번호 없이 통과시킨다)
- 접근: 앞단 잠금(`platform/gate.mjs`)이 비밀번호(`TOOL_PASSWORD`)와 허용 이메일(`TOOL_ALLOWED_EMAILS`)을 확인한다. 503이면 비밀번호 설정이 없는 것이고, 401이면 비밀번호나 이메일이 다른 것이다.
- 실행 방식: 컨테이너는 게이트(3000)와 Next.js 단독 실행 파일 `server.js`(3001)를 함께 띄운다. 이미지는 `npm run build`(standalone) 결과만 담는다.
- 배포: `ax-deploy`(표준 점검 → Railway 빌드·배포 → 확인). 되돌리기: Railway 대시보드의 Deployments에서 이전 배포를 Rollback. DB 변경은 되돌아가지 않는다.
- 주소: (채우기) / Railway 프로젝트·서비스: (채우기) / Supabase 프로젝트: (채우기)
- 백업: (채우기. Supabase 무료 요금제는 자동 백업이 없다)
- 장애 시 확인: `/healthz`, `railway logs`, `npm run db:check`, Supabase 프로젝트가 멈췄는지
- 담당자 연락: `OWNERS`
- 알려진 제한: (채우기)

`npm run lint`(표준 점검 R1~R10)가 통과해야 배포할 수 있습니다.
