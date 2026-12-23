-- 메모 표. 확장 변경(열·표 추가)만 둔다. 적용된 파일은 고치지 말고 새 번호 파일(002_...)을 추가한다.
CREATE TABLE IF NOT EXISTS memo (
  id uuid PRIMARY KEY,
  text varchar(100) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
