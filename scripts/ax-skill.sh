#!/usr/bin/env bash
# 내가 만든 스킬을 회사 서버에 올리고, 동료와 나누고, 받아 쓴다. 권한은 서버가 집행한다.
#   소유(만든 사람): 올리기·받기·공유 변경 전부. 수정 권한: 받기+올리기. 사용 권한: 받기만.
# 사용:
#   ax-skill.sh list                                  내가 만들었거나 공유받은 스킬 보기
#   ax-skill.sh push <skill_id> [폴더]                 스킬 올리기(처음이면 등록까지). 폴더 기본값: ~/.claude/skills/<skill_id>
#   ax-skill.sh pull <skill_id> [폴더]                 서버의 스킬 받기(내 컴퓨터에 고친 내용이 있으면 덮어쓰지 않음)
#   ax-skill.sh share <skill_id> list                 누가 쓸 수 있는지 보기
#   ax-skill.sh share <skill_id> use  <이메일...>      사용 권한 주기(받아서 쓰기만)
#   ax-skill.sh share <skill_id> edit <이메일...>      수정 권한 주기(받기+올리기)
#   ax-skill.sh share <skill_id> remove <이메일...>    권한 빼기
#   ax-skill.sh share <skill_id> clear                모두 빼기(나와 관리자만)
set -euo pipefail
. "$(dirname "$0")/lib.sh"
PACK="$AX_ROOT/scripts/ax-skill-pack.py"
# Git Bash(MSYS)는 "@/tmp/..." 같은 curl 인자를 Windows 경로로 바꿔 주지 않을 수 있어, 있으면 Windows식 경로(C:/...)로 바꿔 쓴다.
winpath() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s' "$1"; fi; }
uid() { id -u 2>/dev/null || echo "${USERNAME:-${USER:-0}}"; }
SKILLS_DIR="${AX_SKILLS_DIR:-$HOME/.claude/skills}"
valid_skill_id() { [[ "$1" =~ ^sk-[a-z0-9-]{2,40}$ ]] || die "스킬 이름은 'sk-'로 시작하는 소문자·숫자·하이픈 5~43자여야 합니다: $1"; }
USAGE="사용법: ax-skill.sh list | push <skill_id> [폴더] | pull <skill_id> [폴더] | share <skill_id> list|use|edit|remove|clear [이메일...]"
cmd="${1:-}"; [ -n "$cmd" ] || die "$USAGE"; shift

case "$cmd" in
list)
  resp=$(api GET /skills ""); st=$(api_status)
  [ "$st" = "200" ] || die "$(explain_error "$st" "$resp")"
  pyx - "$resp" <<'PY'
import json, sys
rows = json.loads(sys.argv[1]).get("skills", [])
ko = {"owner": "내가 만듦", "editor": "수정 가능", "user": "사용만"}
if not rows:
    print("아직 스킬이 없습니다. 만든 스킬은 ax-skill push 로 올릴 수 있습니다.")
for r in rows:
    v = str(r.get("version") or "-")[:8]
    if v[:1].isdigit():
        v = "v" + v   # 서버가 'v2' 꼴이면 그대로, 숫자만 오면 v를 붙인다
    print("%-28s %-8s 담당 %-24s %s  %s" % (r.get("skill_id", ""), ko.get(r.get("role"), r.get("role", "")),
          r.get("owner", ""), v, r.get("description", "")))
PY
  ;;

push)
  id="${1:-}"; [ -n "$id" ] || die "사용법: ax-skill.sh push <skill_id> [폴더]"; valid_skill_id "$id"
  dir="${2:-$SKILLS_DIR/$id}"
  echo "[1/3] 올리기 전 점검(비밀정보·개인정보)"
  desc=$(pyx "$PACK" describe "$dir" "$id") || exit 1
  payload=$(mktemp); trap 'rm -f "$payload" "$API_STATUS_FILE"' EXIT
  pyx "$PACK" pack "$dir" "$id" "$payload" "${AX_DEPLOY_MESSAGE:-push from ax-skill}" || exit 1

  echo "[2/3] 서버에 등록 확인"
  meta=$(api GET "/skills/$id" ""); st=$(api_status)
  case "$st" in
    200) role=$(jget "$meta" role)
         case "$role" in
           owner|editor) ;;
           *) die "이 스킬은 사용 권한만 있어서 올릴 수 없습니다. 수정은 만든 사람($(jget "$meta" owner))에게 수정 권한을 요청하세요." ;;
         esac ;;
    404) body=$(pyx -c 'import json,sys;print(json.dumps({"skill_id":sys.argv[1],"description":sys.argv[2]}, ensure_ascii=False))' "$id" "$desc")
         r=$(api POST /skills "$body" -H "Idempotency-Key: skill-$id-$(uid)"); s2=$(api_status)
         case "$s2" in
           200|201) echo "  새 스킬로 등록했습니다. 만든 사람은 나입니다." ;;
           409) die "이미 다른 사람이 쓰는 이름입니다. 다른 이름을 고르세요: $id" ;;
           429) die "만들 수 있는 스킬 개수 한도를 넘었습니다: $r" ;;
           *) die "$(explain_error "$s2" "$r")" ;;
         esac ;;
    *) die "$(explain_error "$st" "$meta")" ;;
  esac

  echo "[3/3] 소스 올리기"
  resp=$(api PUT "/skills/$id/source" "@$(winpath "$payload")"); st=$(api_status)
  case "$st" in
    200) ver=$(jget "$resp" version)
         pyx "$PACK" stamp "$dir" "$id" "$ver"
         echo "올렸습니다: $id (버전 ${ver:0:12})" ;;
    403) die "이 스킬을 고칠 권한이 없습니다. 만든 사람에게 수정 권한을 요청하세요." ;;
    409) if [ "$(jget "$resp" error)" = "source_changed" ]; then
           die "다른 곳에서 올린 변경이 있어서 덮어쓰지 않았습니다. 서버의 스킬은 그대로 안전합니다. 먼저 ax-skill pull $id 로 최신 것을 받아 합친 뒤 다시 올리세요."
         fi
         die "$(explain_error "$st" "$resp")" ;;
    413) die "스킬이 너무 큽니다." ;;
    422) die "서버 점검에서 거절되었습니다: $(jget "$resp" detail)" ;;
    404) die "서버에 없는 스킬입니다: $id" ;;
    *) die "$(explain_error "$st" "$resp")" ;;
  esac
  ;;

pull)
  id="${1:-}"; [ -n "$id" ] || die "사용법: ax-skill.sh pull <skill_id> [폴더]"; valid_skill_id "$id"
  dir="${2:-$SKILLS_DIR/$id}"
  resp=$(api GET "/skills/$id/source" ""); st=$(api_status)
  case "$st" in
    200) ;;
    404) die "없는 스킬이거나 사용 권한이 없습니다: $id (만든 사람에게 공유를 요청하세요)" ;;
    *) die "$(explain_error "$st" "$resp")" ;;
  esac
  tmpf=$(mktemp); trap 'rm -f "$tmpf" "$API_STATUS_FILE"' EXIT
  printf '%s' "$resp" > "$tmpf"
  pyx "$PACK" unpack "$tmpf" "$dir" "$id" "${AX_FORCE:-}"
  echo "새 대화에서 쓸 수 있습니다. 바로 안 보이면 Claude Code를 다시 시작하세요."
  ;;

share)
  id="${1:-}"; sub="${2:-}"; [ -n "$id" ] && [ -n "$sub" ] || die "$USAGE"
  valid_skill_id "$id"; shift 2
  cur=$(api GET "/skills/$id/share" ""); st=$(api_status)
  case "$st" in
    200) ;;
    403|404) die "내 스킬이 아니거나 서버에 없습니다: $id (공유는 스킬을 만든 사람만 바꿀 수 있습니다)" ;;
    *) die "$(explain_error "$st" "$cur")" ;;
  esac
  show() {
    pyx - "$1" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
u, e = d.get("users", []), d.get("editors", [])
if not u and not e:
    print("공유된 사람이 없습니다. 지금은 만든 사람과 관리자만 쓸 수 있습니다.")
else:
    print("수정 권한(%d명):" % len(e)); [print("  - " + x) for x in e]
    print("사용 권한(%d명):" % len(u)); [print("  - " + x) for x in u]
PY
  }
  if [ "$sub" = "list" ]; then show "$cur"; exit 0; fi
  case "$sub" in
    use|edit|remove) [ "$#" -ge 1 ] || die "이메일을 하나 이상 적어 주세요" ;;
    clear) ;;
    *) die "알 수 없는 명령입니다: $sub (list, use, edit, remove, clear 중 하나)" ;;
  esac
  body=$(pyx - "$sub" "$cur" "$@" <<'PY'
import json, re, sys
sub, cur, args = sys.argv[1], json.loads(sys.argv[2]), [a.strip().lower() for a in sys.argv[3:] if a.strip()]
for a in args:
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", a):
        sys.exit("오류: 이메일 형식이 아닙니다: " + a)
users, editors = list(cur.get("users", [])), list(cur.get("editors", []))
if sub == "use":
    for a in args:
        if a not in editors and a not in users:
            users.append(a)
elif sub == "edit":
    for a in args:
        if a not in editors:
            editors.append(a)
    users = [x for x in users if x not in editors]
elif sub == "remove":
    users = [x for x in users if x not in args]
    editors = [x for x in editors if x not in args]
else:
    users, editors = [], []
print(json.dumps({"users": users, "editors": editors}))
PY
  ) || exit 1
  resp=$(api PUT "/skills/$id/share" "$body"); st=$(api_status)
  case "$st" in
    200) ;;
    400) die "공유하지 못했습니다: $(jget "$resp" hint)$(jget "$resp" error | sed 's/^/ (/;s/$/)/')" ;;
    403|404) die "내 스킬이 아니거나 서버에 없습니다: $id" ;;
    *) die "$(explain_error "$st" "$resp")" ;;
  esac
  show "$resp"
  ;;

*) die "알 수 없는 명령입니다: $cmd. $USAGE" ;;
esac
