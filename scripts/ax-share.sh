#!/usr/bin/env bash
# 내 도구를 같이 쓸 사람(사용 권한)과 같이 고칠 사람(수정 권한)을 정한다.
#   사용 권한: 도구 화면 열기만. 수정 권한: 사용 권한 + 소스 받기·올리기·배포. 공유 변경·보관·삭제는 만든 사람만.
# 사용:
#   ax-share.sh <tool_id> list                          지금 공유된 사람 보기(사용 권한·수정 권한)
#   ax-share.sh <tool_id> add <이메일> [이메일...]        사용 권한 주기
#   ax-share.sh <tool_id> edit <이메일> [이메일...] --yes 수정 권한 주기(--yes 없이는 안내만 출력하고 실행하지 않는다)
#   ax-share.sh <tool_id> unedit <이메일> [이메일...]     수정 권한만 빼기(사용 권한은 남김)
#   ax-share.sh <tool_id> remove <이메일> [이메일...]     사용·수정 권한 모두 빼기
#   ax-share.sh <tool_id> clear                         공유 모두 해제(나와 관리자만)
set -euo pipefail
. "$(dirname "$0")/lib.sh"
id="${1:-}"; cmd="${2:-}"; [ -n "$id" ] && [ -n "$cmd" ] || die "사용법: ax-share.sh <tool_id> list|add|edit|unedit|remove|clear [이메일...] [--yes]"
valid_tool_id "$id"; shift 2

yes=""; args=()
for a in "$@"; do if [ "$a" = "--yes" ]; then yes=1; else args+=("$a"); fi; done
set -- ${args[@]+"${args[@]}"}

if [ "$cmd" = "edit" ] && [ "$yes" != "1" ] && [ "$#" -ge 1 ]; then
  echo "확인이 필요합니다: 수정 권한을 줄까요? (대상: $*)"
  echo "수정 권한을 받은 사람은 이 도구의 소스를 받고, 고쳐서 올리고, 배포할 수 있습니다."
  echo "즉 이 도구를 쓰는 모든 사람의 화면과 동작을 바꿀 수 있습니다. 공유 변경·보관·삭제는 만든 사람만 할 수 있습니다."
  echo "(직원이 '네'라고 답하면 --yes 를 붙여 다시 실행합니다. 아직 아무것도 바꾸지 않았습니다.)"
  exit 2
fi

cur=$(api GET "/tools/$id/share" ""); st=$(api_status)
case "$st" in
  200) ;;
  403|404) die "내 도구가 아니거나 서버에 없습니다: $id (공유와 수정 권한은 도구를 만든 사람만 바꿀 수 있습니다)" ;;
  *) die "$(explain_error "$st" "$cur")" ;;
esac

show() {
  pyx - "$1" <<'PY'
import json, sys
d = json.loads(sys.argv[1])
ed = d.get("editors") or []
us = [e for e in (d.get("emails") or []) if e not in ed]
if not us and not ed:
    print("공유된 사람이 없습니다. 지금은 만든 사람과 관리자만 열 수 있습니다.")
else:
    print("수정 권한(%d명, 소스 받기·올리기·배포 가능):" % len(ed)); [print("  - " + e) for e in ed]
    print("사용 권한(%d명, 화면 열기만):" % len(us)); [print("  - " + e) for e in us]
PY
}

if [ "$cmd" = "list" ]; then show "$cur"; exit 0; fi

case "$cmd" in
  add|edit|unedit|remove) [ "$#" -ge 1 ] || die "이메일을 하나 이상 적어 주세요" ;;
  clear) ;;
  *) die "알 수 없는 명령입니다: $cmd (list, add, edit, unedit, remove, clear 중 하나)" ;;
esac

body=$(pyx - "$cmd" "$cur" "$@" <<'PY'
import json, re, sys
cmd, d, args = sys.argv[1], json.loads(sys.argv[2]), [a.strip().lower() for a in sys.argv[3:] if a.strip()]
for a in args:
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", a):
        sys.exit("오류: 이메일 형식이 아닙니다: %s (회사 슬랙 로그인에 쓰는 주소를 정확히 적어 주세요)" % a)
editors = list(d.get("editors") or [])
users = [e for e in (d.get("emails") or []) if e not in editors]
if cmd == "add":
    users += [a for a in args if a not in users and a not in editors]
elif cmd == "edit":
    editors += [a for a in args if a not in editors]
    users = [e for e in users if e not in editors]
elif cmd == "unedit":
    gone = [e for e in editors if e in args]
    editors = [e for e in editors if e not in args]
    users += [e for e in gone if e not in users]      # 수정 권한만 빼면 사용 권한은 남긴다
elif cmd == "remove":
    users = [e for e in users if e not in args]
    editors = [e for e in editors if e not in args]
else:
    users, editors = [], []
# emails 는 사용 권한을 가진 모든 사람(수정 권한자 포함, 옛 서버·옛 플러그인과 같은 뜻), editors 는 수정 권한자
print(json.dumps({"emails": users + editors, "editors": editors}))
PY
) || exit 1

resp=$(api PUT "/tools/$id/share" "$body"); st=$(api_status)
case "$st" in
  200) ;;
  400) die "공유하지 못했습니다: $(jget "$resp" hint)$(jget "$resp" error | sed 's/^/ (/;s/$/)/')" ;;
  403|404) die "내 도구가 아니거나 서버에 없습니다: $id (수정 권한은 도구를 만든 사람만 줄 수 있습니다)" ;;
  409) if is_archived_resp "$st" "$resp"; then die "$(archived_message)"; fi; die "$(explain_error "$st" "$resp")" ;;
  502) echo "공유 목록은 저장했지만 도구에 바로 적용하지 못했습니다. 다음 배포 때 적용됩니다." ; exit 0 ;;
  *) die "$(explain_error "$st" "$resp")" ;;
esac

show "$resp"
if [ "$(jget "$resp" applied)" = "True" ] || [ "$(jget "$resp" applied)" = "true" ]; then
  echo "도구에 바로 적용했습니다. 반영에는 보통 2~4분이 걸립니다."
else
  echo "아직 배포 전인 도구라 목록만 저장했습니다. 첫 배포 때 적용됩니다."
fi
