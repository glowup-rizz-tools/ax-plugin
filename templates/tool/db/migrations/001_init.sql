-- 확장 변경만 둔다(표·열 추가). 이미 적용된 파일은 고치지 않고 새 번호 파일을 추가한다.
CREATE TABLE IF NOT EXISTS product (
  id uuid PRIMARY KEY,
  name varchar(100) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
