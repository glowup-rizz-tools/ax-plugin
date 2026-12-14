#!/usr/bin/env bash
# 새 도구를 만든다: 로컬에 템플릿 폴더를 만들고, 회사 서버에 등록한 뒤 저장소를 준비시킨다. 같은 tool_id로 다시 실행해도 안전하다.
# 사용: ax-create.sh ax-my-tool          (현재 폴더 아래 ax-my-tool/ 이 만들어진다. 화면 없는 도구)
#       ax-create.sh ax-my-tool --web    (화면이 있는 도구: Next.js 틀로 시작한다)
set -euo pipefail
. "$(dirname "$0")/lib.sh"
id=""; kind="tool"
for a in "$@"; do
  case "$a" in
    --web) kind="web" ;;
    -*) die "알 수 없는 옵션입니다: $a (사용법: ax-create.sh <tool_id> [--web])" ;;
    *) [ -z "$id" ] || die "도구 이름은 하나만 적어 주세요"; id="$a" ;;
  esac
done
[ -n "$id" ] || die "사용법: ax-create.sh <tool_id> [--web]"; valid_tool_id "$id"
owner="${AX_USER_EMAIL:-$(pyx "$AX_ROOT/scripts/ax-login.py" --email 2>/dev/null || true)}"
[ -n "$owner" ] || die "담당자 이메일을 알 수 없습니다. ax-login으로 로그인하세요"
tpl="$AX_ROOT/templates/$kind"; [ -d "$tpl" ] || die "템플릿이 없습니다(플러그인을 업데이트하세요)"

echo "[1/3] 내 컴퓨터에 도구 폴더 만들기: ./$id$([ "$kind" = web ] && echo " (화면 도구)")"
if [ -e "$id" ]; then
  echo "  이미 폴더가 있어 그대로 둡니다(덮어쓰지 않음)."
else
  mkdir -p "$id"
  (cd "$tpl" && tar cf - .) | (cd "$id" && tar xf -)
  pyx - "$id" "$id" "$owner" <<'PY'
import os, sys
root, tool, owner = sys.argv[1:4]
for d, _, fs in os.walk(root):
    for f in fs:
        p = os.path.join(d, f)
        try:
            s = open(p, encoding="utf-8", newline="").read()
        except Exception:
            continue
        n = s.replace("__TOOL_ID__", tool).replace("__OWNER__", owner)
        if n != s:
            open(p, "w", encoding="utf-8", newline="").write(n)   # Windows에서 줄바꿈이 CRLF로 바뀌지 않게 그대로 쓴다
PY
  echo "  완료. 담당자: $owner"
fi

echo "[2/3] 회사 서버에 도구 등록"
resp=$(api POST /tools "{\"tool_id\":\"$id\"}" -H "Idempotency-Key: create-$id-$(id -u)")
st=$(api_status)
case "$st" in
  200|201) echo "  등록되었습니다." ;;
  409)
    api GET "/tools/$id" >/dev/null
    [ "$(api_status)" = "200" ] || die "이미 다른 사람이 쓰는 이름입니다. 다른 이름을 고르세요: $id"
    echo "  이미 등록된 내 도구입니다. 이어서 진행합니다." ;;
  429) die "$(limit_message "$resp")" ;;
  *) die "$(explain_error "$st" "$resp")" ;;
esac

echo "[3/3] 저장소 준비(서버가 대신 만듭니다)"
resp=$(api POST "/tools/$id/provision" "")
st=$(api_status)
[ "$st" = "200" ] || die "저장소 준비 실패: $(explain_error "$st" "$resp")"
echo
echo "도구가 준비되었습니다: $id"
echo "다음: ./$id 폴더의 코드를 고친 뒤, ax-deploy 로 배포를 요청하세요."
echo "먼저 ax-tool.json 의 purpose(도구가 하는 일)를 채워야 배포 점검을 통과합니다."
