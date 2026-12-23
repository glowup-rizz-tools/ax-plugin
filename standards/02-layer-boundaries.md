# 표준 2. 계층 경계 규칙

도구가 개발팀으로 넘어왔을 때 **구조 때문에 읽기 어렵거나 고치기 위험한 일이 없도록** 최소 구조를 정합니다. 자동 점검은 R6입니다.

## 계층과 의존 방향
```
ui ──► services ──► repositories ──► domain
              └───► adapters    ──► domain
(조립: app.ts, server.ts)     (설정: config.ts = 환경 변수를 읽는 유일한 곳)
```
| 계층 | 위치 | 한다 | 하지 않는다 |
|---|---|---|---|
| ui | `src/ui` | HTTP 입출력, 입력 검증, 응답 모양 | 업무 규칙, DB 직접 접근 |
| services | `src/services` | 업무 규칙, 권한 판단에 필요한 흐름 | HTTP 객체 사용, 화면 가져오기 |
| repositories | `src/repositories` | DB·파일 저장소 접근 | 업무 규칙, HTTP 응답 |
| adapters | `src/adapters` | 외부 서비스 호출(메신저, 결제 등) | 업무 규칙 |
| domain | `src/domain` | 타입, 순수 규칙 | 다른 계층 가져오기, 입출력 |

## 금지 규칙(위반하면 점검 실패)
1. 다른 계층은 `ui`를 가져오지 않는다. `ui`는 `repositories`를 직접 가져오지 않는다. `domain`은 어떤 계층도 가져오지 않는다.
2. DB·외부 SDK 라이브러리(`pg`, `@aws-sdk/*`, `redis`, `prisma` 등)는 `repositories`/`adapters`에서만 쓴다.
3. 외부 호출(`fetch` 등)은 `adapters`/`repositories`에서만 한다.
4. `process.env`는 `src/config.ts`에서만 읽는다.
5. `src` 바로 아래에는 위 계층 폴더와 `app.ts`, `server.ts`, `config.ts`만 둔다.

## 도구 자체 데이터 저장
- 데이터는 Supabase(PostgreSQL)의 도구 전용 스키마에 둔다. 스키마 이름은 도구 이름에서 만든다(`ax-my-tool` → `ax_my_tool`, 바꾸려면 `DB_SCHEMA`). 다른 도구의 스키마를 직접 읽거나 쓰지 않는다.
- 접속 코드는 `src/repositories/`에서만 쓰고(R6), 환경 변수는 `src/config.ts`에서만 읽는다. 접속은 암호화되며, `DATABASE_CA_CERT`를 넣으면 서버 인증서까지 확인한다.
- 표 변경은 `db/migrations/NNN_이름.sql`로 한다(확장 변경만, 적용된 파일은 수정 금지). 서버 시작 시 `pg_advisory_lock`으로 한 대씩 순서대로 적용된다.
- `DATABASE_URL`이 없으면 로컬·테스트에서는 메모리에 저장하고, 배포 환경에서는 오류를 낸다(데이터가 조용히 사라지지 않게).

## 데이터 접근 원칙(권한)
- 화면에서 Supabase를 직접 부르지 않는다. 서버의 저장소 계층을 거친다.
- 캐시를 쓰면 키에 사용자·권한 범위를 포함하고, 권한 회수 시 만료되게 한다.
- 접속 비밀번호를 아는 사람은 모두 같은 데이터를 본다. 사람마다 볼 수 있는 범위가 달라야 하거나 개인정보·급여·계약 정보를 다루면 개발팀과 상의한다.
- 접속은 앞단 잠금(`platform/gate.mjs`, 고치지 않는 파일)이 막는다. 접속 비밀번호(`TOOL_PASSWORD`)와, 있으면 허용 이메일 목록(`TOOL_ALLOWED_EMAILS`)을 확인하고 입력한 이메일을 `x-ax-user` 헤더로 앱에 넘긴다. **본인 확인이 아니므로** 권한 판단의 근거로 쓰지 않는다.

## 새 기능을 넣을 때 순서
도메인 타입 → 저장소 인터페이스 → 서비스 규칙 → ui 연결 → 테스트. 계층을 건너뛰는 지름길(ui에서 DB 직접 호출)은 만들지 않는다.

## 테스트
- 서비스는 저장소를 가짜로 바꿔 단위 시험하고, ui는 서버를 띄워 HTTP로 시험한다(템플릿 `test/` 참고).
- 테스트 파일이 없으면 R7에서 막힌다.
