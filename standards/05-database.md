# 표준 5. DB 구조 규칙

대상: 데이터를 저장하는 모든 도구. 목적은 따로 만든 도구들을 나중에 **하나의 애플리케이션으로 합칠 때 표와 데이터를 그대로 옮길 수 있게** 하는 것입니다.

기준 DB는 **PostgreSQL**입니다. MySQL, SQLite, 엑셀·구글 시트에 저장하던 도구도 이 구조로 옮깁니다.

규칙마다 근거를 표시합니다.
- **[팀]** 개발팀이 서비스 개발에 쓰는 표준에서 가져온 규칙
- **[관례]** 개발팀의 실제 DB에서 공통으로 쓰는 방식
- **[합치기]** 도구를 합치기 위해 새로 더한 규칙(개발팀 확인 전 초안)

## 1. 관계: 논리 FK
1. **물리 FOREIGN KEY를 만들지 않는다.** `REFERENCES`, `ON DELETE CASCADE`도 쓰지 않는다. 참조가 맞는지는 코드와 트랜잭션으로 지킨다. `NOT NULL`, `UNIQUE`, `CHECK`는 그대로 쓴다. [팀]
2. **관계마다 의미와 삭제 정책을 마이그레이션 주석에 적는다.** [팀]
   - 의미: 부모가 지금 있어야 하는 참조인지, 과거 값을 남기는 기록인지
   - 삭제 정책: 부모를 지울 때 막는다 / 자식도 처리한다 / 참조를 비운다 중 하나
3. **자식을 넣거나 참조를 바꿀 때** 같은 트랜잭션에서 부모를 `SELECT ... FOR SHARE`로 잠그고 있는지 확인한다. 정원·합계 한도처럼 같은 부모 아래 쓰기 순서를 맞춰야 하면 `FOR UPDATE`를 쓴다. [팀]
4. **부모를 지우거나 비활성화할 때** 부모를 `FOR UPDATE`로 먼저 잠그고, 자식을 잠금 읽기로 확인한 뒤 삭제 정책대로 처리한다. [팀]
5. **최종 확인과 쓰기는 같은 트랜잭션에서 한다.** 화면에서 미리 확인한 결과만 믿지 않는다. [팀]
6. 화면, 예약 작업, 일괄 처리, 직접 실행하는 SQL이 **모두 같은 규칙**을 따른다. [팀]
7. 관계 컬럼에는 **그 컬럼으로 시작하는 인덱스**를 둔다. [팀]
8. 부모 없이 남은 행을 발견해도 근거 없이 자동으로 지우지 않는다. [팀]

## 2. 이름
| 대상 | 규칙 | 예 | 근거 |
|---|---|---|---|
| 표 | 소문자 snake_case, 단수형 | `shoot_schedule` | [관례] |
| 기본키 | `id` | `id` | [관례] |
| 관계 컬럼 | `<대상 표>_id` | `shoot_schedule_id` | [관례] |
| 시각 / 날짜 | `<동작>_at` / `<이름>_date` | `created_at`, `shoot_date` | [관례] |
| 유일 제약 | `uk_<표>_<컬럼>` | `uk_product_code` | [관례] |
| 검사 제약 | `ck_<표>_<내용>` | `ck_product_status` | [관례] |
| 인덱스 | `ix_<표>_<컬럼>` | `ix_checklist_item_shoot_schedule_id` | [관례] |

- 표 이름에는 업무 대상이 드러나야 한다. `data`, `list`, `item`, `table1`처럼 다른 도구와 겹치기 쉬운 이름은 쓰지 않는다. [합치기]
- 예약어(`user`, `order`, `group` 등)는 표·컬럼 이름으로 쓰지 않는다. [합치기]

## 3. 타입 (PostgreSQL)
| 값 | 타입 | 규칙 |
|---|---|---|
| 기본키 `id` | `uuid` | UUID를 앱에서 만든다. `serial`·`bigserial`·`IDENTITY` 순번은 도구를 합칠 때 번호가 겹치므로 쓰지 않는다 [합치기] |
| 시각 | `timestamptz` | UTC 기준으로 저장하고 화면에서 한국 시각으로 바꾼다. 시간대가 없는 `timestamp`는 쓰지 않는다 [팀] |
| 업무 날짜 | `date` | 한국 날짜 기준. 시각과 섞지 않는다 [팀] |
| 금액 | `bigint` | 원 단위 정수. 소수가 필요하면 `numeric`. `real`·`double precision` 금지 [팀] |
| 상태 | `varchar(16~32)` + `CHECK` | 영문 대문자 코드(`DRAFT`, `DONE`). DB 전용 `ENUM` 타입은 쓰지 않는다 [관례] |
| 예/아니오 | `boolean` | `is_` 로 시작 [관례] |
| 글 | `text` 또는 `varchar(n)` | 길이 제한이 업무 규칙이면 `varchar(n)`으로 적는다 [합치기] |
| 파일 | 저장 위치와 이름만 | 파일 내용은 DB에 넣지 않는다 [합치기] |

- 한 칸에 여러 값을 쉼표나 배열 타입으로 넣지 않는다. 표를 나눈다. `jsonb`는 외부에서 받은 원본을 보관할 때만 쓴다. [합치기]

## 4. 모든 표의 공통 컬럼
| 컬럼 | 필수 | 내용 | 근거 |
|---|---|---|---|
| `id` | 예 | UUID | [합치기] |
| `created_at` | 예 | 만든 시각(UTC). `DEFAULT now()` | [관례] |
| `updated_at` | 수정되는 표만 | 마지막 수정 시각(UTC) | [관례] |
| `created_by` | 사람이 만드는 표만 | 만든 직원의 회사 이메일(소문자) | [합치기] |
| `deleted_at` | 복구가 필요한 표만 | 지운 시각. 조회할 때 반드시 제외한다 | [관례] |

## 5. 여러 도구가 함께 쓰는 데이터 [합치기]
- **직원**은 회사 이메일(소문자)로 가리킨다. 이름은 표시용이며 식별에 쓰지 않는다. 도구 안에 비밀번호나 별도 회원 표를 만들지 않는다.
- **상품·브랜드·크리에이터·주문**처럼 이미 회사 시스템에 있는 대상은 그 시스템의 번호를 `<시스템>_<대상>_id`에 저장한다. 번호를 모르면 이름만 저장하지 말고, 나중에 연결할 수 있게 번호 컬럼을 비워 둔다.
- 다른 도구나 서비스의 DB를 직접 읽거나 쓰지 않는다. API나 파일로 주고받는다. [팀]

## 6. 중복과 기록
- 업무상 하나만 있어야 하는 값은 `UNIQUE`로 막는다. UUID 기본키만으로는 업무 중복을 막지 못한다. `NULL`은 여러 개 들어갈 수 있으니 함께 확인한다. [팀]
- 금액·승인·감사 기록은 덮어쓰거나 지우지 않는다. 잘못된 기록은 정정 기록을 새로 쌓는다. [팀]

## 7. 구조 변경(마이그레이션)
- 표 구조는 `db/migrations/NNN_설명.sql` 파일로만 바꾼다. DB에서 직접 고치지 않는다. [팀]
- 이미 적용한 파일은 수정하지 않고 새 번호 파일을 추가한다. [팀]
- 이름 변경·삭제는 **추가 → 옮기기 → 제거** 세 단계로 나눈다. [팀]
- 파일에 비밀번호, 접속 주소, 실제 고객 정보를 넣지 않는다. [팀]

## 예시
```sql
-- 001_create_shoot_schedule.sql
CREATE TABLE shoot_schedule (
  id          uuid         PRIMARY KEY,
  title       varchar(200) NOT NULL,
  shoot_date  date         NOT NULL,
  status      varchar(16)  NOT NULL,
  created_by  varchar(255) NOT NULL,
  created_at  timestamptz  NOT NULL DEFAULT now(),
  updated_at  timestamptz  NOT NULL DEFAULT now(),
  CONSTRAINT ck_shoot_schedule_status CHECK (status IN ('DRAFT', 'CONFIRMED', 'DONE'))
);

-- 관계: checklist_item.shoot_schedule_id -> shoot_schedule.id (논리 FK)
-- 의미: 촬영 일정이 지금 있어야 하는 참조
-- 삭제 정책: 일정을 지우면 같은 트랜잭션에서 항목도 지운다
CREATE TABLE checklist_item (
  id                 uuid         PRIMARY KEY,
  shoot_schedule_id  uuid         NOT NULL,
  content            varchar(500) NOT NULL,
  is_done            boolean      NOT NULL DEFAULT false,
  created_at         timestamptz  NOT NULL DEFAULT now(),
  updated_at         timestamptz  NOT NULL DEFAULT now()
);
CREATE INDEX ix_checklist_item_shoot_schedule_id ON checklist_item (shoot_schedule_id);
```

## 이미 만든 도구를 맞출 때
1. 원본 데이터를 백업하고, 표마다 행 수를 적어 둔다.
2. 순번 `id`는 UUID로 바꾸고, 이전 번호는 `legacy_id`에 남겨 관계를 다시 연결한다.
3. 물리 FK를 없애기 전에 부모 없는 행이 있는지 검사하고, 쓰기·삭제 코드에 1절의 확인을 먼저 넣는다. 순서를 바꾸면 그사이 부모 없는 행이 생긴다.
4. 시각을 UTC로 바꿀 때 원래 값이 한국 시각인지 먼저 확인한다(9시간 차이).
5. 옮긴 뒤 행 수, 금액 합계, 표본 데이터를 원본과 비교한다.

## 자동 점검
`npm run lint`의 R10이 `db/migrations/*.sql`에서 다음을 막습니다: 물리 FK, 순번 ID, 시간대 없는 `timestamp`, 근사값 타입(`real`, `double precision`, `money`), `ENUM`, 규칙에 맞지 않는 파일 이름.
나머지(관계 주석과 삭제 정책, 이름, 공통 컬럼, 인덱스)는 자동으로 확인하지 않으므로 표를 만들 때와 인계할 때 직접 봅니다.
