#!/usr/bin/env bash
# 내 도구를 보관하거나 보관을 풀고, 내 도구 목록을 본다. 보관하면 링크 접속이 막히고 개수 한도에서 빠진다. 데이터는 지우지 않는다(삭제 기능은 없다).
# 사용:
#   ax-archive.sh list                       내 도구와 상태, 개수 현황
#   ax-archive.sh archive <tool_id> --yes    보관(--yes 없이는 확인 질문만 출력하고 실행하지 않는다)
#   ax-archive.sh unarchive <tool_id>        보관 해제(개수 한도 안에서만)
set -euo pipefail
. "$(dirname "$0")/lib.sh"
USAGE="사용법: ax-archive.sh list | archive <tool_id> --yes | unarchive <tool_id>"
cmd="${1:-}"; [ -n "$cmd" ] || die "$USAGE"; shift

set_status() {  # set_status <id> <상태>
  local resp; resp=$(api POST "/tools/$1/status" "{\"status\":\"$2\"}"); st=$(api_status)
  RESP="$resp"
}

case "$cmd" in
list)
  me="${AX_USER_EMAIL:-$(pyx "$AX_ROOT/scripts/ax-login.py" --email 2>/dev/null || true)}"
  resp=$(api GET /tools ""); st=$(api_status)
  [ "$st" = "200" ] || die "$(explain_error "$st" "$resp")"
  pyx - "$resp" "$me" <<'PY'
import json, sys
d = json.loads(sys.argv[1]); me = sys.argv[2].lower()
ko = {"active": "쓰는 중", "archived": "보관됨", "provisioning": "준비 중", "draft": "만드는 중", "preview": "점검 중", "stopped": "멈춤", "failed": "준비 실패"}
rows = []
for t in d.get("tools", []):
    mine = (t.get("my_role") or t.get("role")) == "owner" or (not (t.get("my_role") or t.get("role")) and str(t.get("owner_id", "")).lower() == me)
    if mine:
        rows.append(t)
if not rows:
    print("내가 만든 도구가 없습니다.")
for t in sorted(rows, key=lambda x: (x.get("status") == "archived", x.get("tool_id", ""))):
    print("%-30s %s" % (t.get("tool_id", ""), ko.get(t.get("status"), t.get("status", ""))))
lim = d.get("limits") or {}
if lim.get("per_user"):
    print("\n쓰는 도구 %s개 / 최대 %s개 (보관한 도구는 개수에 들어가지 않습니다)" % (lim.get("mine", "?"), lim["per_user"]))
else:
    n = sum(1 for t in rows if t.get("status") != "archived")
    print("\n보관하지 않은 도구 %d개 (보관한 도구는 개수에 들어가지 않습니다)" % n)
PY
  ;;

archive)
  id="${1:-}"; [ -n "$id" ] || die "사용법: ax-archive.sh archive <tool_id> --yes"; valid_tool_id "$id"
  if [ "${2:-}" != "--yes" ]; then
    echo "확인이 필요합니다: $id 를 보관할까요?"
    echo "보관하면 링크 접속이 막히고 개수에서 빠집니다. 데이터는 남습니다. 나중에 보관을 풀 수 있습니다."
    echo "(직원이 '네'라고 답하면 --yes 를 붙여 다시 실행합니다. 아직 아무것도 바꾸지 않았습니다.)"
    exit 2
  fi
  set_status "$id" archived
  case "$st" in
    200) echo "보관했습니다: $id"; echo "링크 접속이 막혔고 개수에서 빠졌습니다. 데이터는 그대로 남아 있습니다. 다시 쓰려면 보관을 풀 수 있습니다." ;;
    403) die "이 작업은 도구를 만든 사람만 할 수 있습니다: $id (수정 권한이 있어도 보관은 만든 사람만 합니다)" ;;
    404) die "내 도구가 아니거나 없는 도구입니다: $id (목록은 ax-archive list)" ;;
    502) die "보관 처리에 실패해 상태를 바꾸지 않았습니다. 잠시 뒤 다시 시도하세요" ;;
    409) if [ "$(jget "$RESP" from)" = "archived" ]; then echo "이미 보관된 도구입니다: $id"; exit 0; fi
         die "지금 상태($(jget "$RESP" from))에서는 보관할 수 없습니다. 잠시 뒤 다시 시도하세요." ;;
    *) die "$(explain_error "$st" "$RESP")" ;;
  esac
  ;;

unarchive)
  id="${1:-}"; [ -n "$id" ] || die "사용법: ax-archive.sh unarchive <tool_id>"; valid_tool_id "$id"
  set_status "$id" active
  case "$st" in
    200) echo "보관을 풀었습니다: $id"
         if [ "$(jget "$RESP" status)" = "draft" ]; then echo "한 번도 배포한 적이 없는 도구라 '만드는 중' 상태로 돌아갔습니다. 배포(ax-deploy)하면 링크가 생깁니다."
         else echo "다시 개수에 들어갑니다. 링크는 반영되는 데 몇 분 걸릴 수 있습니다."; fi ;;
    403) die "이 작업은 도구를 만든 사람만 할 수 있습니다: $id (수정 권한이 있어도 보관 해제는 만든 사람만 합니다)" ;;
    404) die "내 도구가 아니거나 없는 도구입니다: $id (목록은 ax-archive list)" ;;
    502) die "보관을 풀지 못해 상태를 바꾸지 않았습니다. 잠시 뒤 다시 시도하세요" ;;
    429) die "$(limit_message "$RESP")" ;;
    409) if [ "$(jget "$RESP" from)" = "active" ]; then echo "이미 쓰는 중인 도구입니다: $id"; exit 0; fi
         die "이 도구는 보관을 풀 수 없는 상태입니다($(jget "$RESP" from)). 보관 상태인 도구만 풀 수 있습니다." ;;
    *) die "$(explain_error "$st" "$RESP")" ;;
  esac
  ;;

*) die "알 수 없는 명령입니다: $cmd. $USAGE" ;;
esac
