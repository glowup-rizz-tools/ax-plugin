#!/usr/bin/env bash
# 서버에 저장된 내 도구의 최신 소스를 받아 온다(컴퓨터를 바꾸었거나 폴더를 잃었을 때).
# 사용: ax-pull.sh ax-my-tool            (현재 폴더 아래 ax-my-tool/ 에 받는다. 폴더가 이미 있으면 ax-my-tool-받은소스/ 에 따로 받는다)
#       ax-pull.sh ax-my-tool --diff     (내 폴더와 받은소스 폴더의 차이 목록. 서버에 요청하지 않는다)
#       ax-pull.sh ax-my-tool --finish   (합치기를 마침: .ax-sync 를 내 폴더로 옮기고 받은소스를 보관함으로 치운다)
set -euo pipefail
. "$(dirname "$0")/lib.sh"
id="${1:-}"; [ -n "$id" ] || die "사용법: ax-pull.sh <tool_id> [--diff | --finish]"; valid_tool_id "$id"
mode="${2:-}"
mine="${AX_TOOL_DIR:-./$id}"; theirs="./$id-받은소스"

# --diff: 내 폴더와 서버에서 받은 폴더(<tool_id>-받은소스)가 어떻게 다른지 보여 준다
if [ "$mode" = "--diff" ]; then
  [ -d "$mine" ] && [ -d "$theirs" ] || die "비교할 폴더가 없습니다. 먼저 ax-pull.sh $id 로 서버 소스를 받으세요($mine 과 $theirs 가 모두 있어야 합니다)"
  pyx - "$mine" "$theirs" <<'PY'
import filecmp, os, sys
mine, theirs = sys.argv[1], sys.argv[2]
SKIP_DIRS = {"node_modules", ".git", "dist", ".next", ".claude"}
def files(root):
    out = {}
    for d, ds, fs in os.walk(root):
        ds[:] = [x for x in ds if x not in SKIP_DIRS]
        for f in fs:
            if f in (".DS_Store", ".ax-sync") or f.endswith((".log", ".tsbuildinfo")) or (f.startswith(".env") and f != ".env.example"):
                continue
            p = os.path.join(d, f)
            if os.path.isfile(p) and not os.path.islink(p):
                out[os.path.relpath(p, root).replace(os.sep, "/")] = p
    return out
a, b = files(mine), files(theirs)
# 회사가 관리하는 파일(점검 규칙·Dockerfile·접근 게이트 등)은 서버 것이 항상 맞고 올려도 무시되므로 비교에서 뺀다
def managed(k):
    return k.startswith((".github/", "platform/")) or k in ("Dockerfile", "scripts/check-standards.mjs", ".dockerignore")
hidden = sorted(k for k in set(a) | set(b) if managed(k))
a = {k: v for k, v in a.items() if not managed(k)}; b = {k: v for k, v in b.items() if not managed(k)}
only_mine = sorted(set(a) - set(b)); only_theirs = sorted(set(b) - set(a))
differ = sorted(k for k in set(a) & set(b) if not filecmp.cmp(a[k], b[k], shallow=False))
print("내 폴더에만 있는 파일(%d):" % len(only_mine)); [print("  + " + k) for k in only_mine]
print("서버에만 있는 파일(%d):" % len(only_theirs)); [print("  - " + k) for k in only_theirs]
print("양쪽에 있지만 내용이 다른 파일(%d):" % len(differ)); [print("  ~ " + k) for k in differ]
if hidden:
    print("(회사가 관리하는 파일 %d개는 비교에서 뺐습니다. 서버 것이 항상 맞습니다)" % len(hidden))
if not (only_mine or only_theirs or differ):
    print("두 폴더의 내용이 같습니다. 합칠 것이 없습니다(바로 합치기 완료로 넘어가도 됩니다).")
PY
  exit 0
fi

# --finish: 합치기를 마친 뒤 서버 기준 버전 표시(.ax-sync)를 내 폴더로 옮기고 받은소스 폴더를 보관함으로 치운다. 이걸 해야 다음 배포가 충돌 없이 올라간다
if [ "$mode" = "--finish" ]; then
  [ -d "$mine" ] || die "내 도구 폴더가 없습니다: $mine"
  [ -d "$theirs" ] && [ -f "$theirs/.ax-sync" ] || die "받은 소스 폴더가 없습니다: $theirs (먼저 ax-pull.sh $id 로 받으세요)"
  cp "$theirs/.ax-sync" "$mine/.ax-sync"
  keep="${HOME}/.ax/merged/$id-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$(dirname "$keep")"; mv "$theirs" "$keep"
  echo "합치기를 마쳤습니다. 이제 배포할 수 있습니다(ax-deploy)."
  echo "받은소스 폴더는 지우지 않고 보관함으로 옮겼습니다(필요하면 되돌릴 수 있습니다): $keep"
  exit 0
fi

dest="$mine"
if [ -e "$dest" ] && [ -n "$(ls -A "$dest" 2>/dev/null)" ] && [ -z "${AX_FORCE:-}" ]; then
  dest="./$id-받은소스"
  [ ! -e "$dest" ] || die "$dest 폴더도 이미 있습니다. 지우거나 이름을 바꾼 뒤 다시 실행하세요"
  echo "내 폴더가 이미 있어서 덮어쓰지 않고 $dest 에 받습니다. 두 폴더를 비교해 합친 뒤 배포하세요."
fi
resp=$(api GET "/tools/$id/source" ""); st=$(api_status)
case "$st" in
  200) ;;
  403) die "이 도구의 소스를 받을 권한이 없습니다. 만든 사람에게 수정 권한을 요청하세요(사용 권한만으로는 받을 수 없습니다): $id" ;;
  404) die "내 도구가 아니거나 서버에 없습니다: $id (동료의 도구라면 만든 사람에게 수정 권한을 요청하세요)" ;;
  409) if is_archived_resp "$st" "$resp"; then die "$(archived_message)"; fi
       die "아직 저장소가 준비되지 않은 도구입니다. 먼저 ax-create $id 를 실행하세요" ;;
  413) die "소스가 너무 커서 받을 수 없습니다. 플랫폼 담당자에게 문의하세요" ;;
  *) die "$(explain_error "$st" "$resp")" ;;
esac
mkdir -p "$dest"
pyx - "$dest" "$resp" <<'PY'
import base64, json, os, sys
dest, raw = sys.argv[1], sys.argv[2]
d = json.loads(raw)
n = 0
for f in d["files"]:
    rel = os.path.normpath(f["path"])
    if rel.startswith("..") or os.path.isabs(rel):
        sys.exit("오류: 안전하지 않은 경로가 있어 중단했습니다: " + f["path"])
    p = os.path.join(dest, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as fh:
        fh.write(base64.b64decode(f["content_base64"]))
    n += 1
open(os.path.join(dest, ".ax-sync"), "w").write(d["commit"])
print("받았습니다: 파일 %d개 → %s" % (n, dest))
PY
