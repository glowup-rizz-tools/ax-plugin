#!/usr/bin/env bash
# 도구를 배포한다: 로컬 폴더를 서버에 올리고, 서버가 점검·이미지 등록·반영하는 것을 기다린다.
# 사용: ax-deploy.sh ax-my-tool   (현재 폴더 아래 ax-my-tool/ 을 올린다. AX_TOOL_DIR로 폴더 지정 가능)
set -euo pipefail
. "$(dirname "$0")/lib.sh"
id="${1:-}"; [ -n "$id" ] || die "사용법: ax-deploy.sh <tool_id>"; valid_tool_id "$id"
dir="${AX_TOOL_DIR:-./$id}"; [ -d "$dir" ] || die "폴더가 없습니다: $dir (먼저 ax-create로 만들거나, 도구 폴더가 있는 위치에서 실행하세요)"

echo "[1/4] 내 컴퓨터에서 빠른 점검"
if [ -f "$dir/package.json" ] && command -v npm >/dev/null && [ -d "$dir/node_modules" ] \
   && pyx -c 'import json,sys;sys.exit(0 if "lint" in json.load(open(sys.argv[1])).get("scripts",{}) else 1)' "$dir/package.json"; then
  (cd "$dir" && npm run --silent lint) || die "표준 점검에 걸렸습니다. 위 내용을 고친 뒤 다시 배포하세요(서버에 올리지 않았습니다)."
  echo "  통과"
else
  echo "  건너뜀(로컬 점검 도구가 없어도 서버가 같은 점검을 합니다)"
fi

echo "[2/4] 코드를 서버에 올리기"
payload=$(mktemp); trap 'rm -f "$payload" "$API_STATUS_FILE"' EXIT
pyx - "$dir" "$payload" "${AX_DEPLOY_MESSAGE:-deploy from ax-deploy}" "${AX_FORCE:-}" <<'PY'
import base64, fnmatch, json, os, sys
root, out, msg, force = sys.argv[1:5]
SKIP_DIRS = {"node_modules", ".git", "dist", ".next", ".claude"}   # .next 는 화면 도구의 빌드 결과(서버가 다시 빌드한다). .claude 는 내 컴퓨터의 Claude Code 개인 설정(허용 명령 등)이라 서버에 올리지 않는다
def skip_file(n):
    if n in (".DS_Store", ".ax-sync") or fnmatch.fnmatch(n, "*.log") or fnmatch.fnmatch(n, "*.tsbuildinfo"):
        return True
    if n.startswith(".env") and n != ".env.example":
        return True
    return False
files = []
for d, dirs, fs in os.walk(root):
    dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
    for f in sorted(fs):
        if skip_file(f):
            continue
        p = os.path.join(d, f)
        if os.path.islink(p) or not os.path.isfile(p):
            continue
        rel = os.path.relpath(p, root).replace(os.sep, "/")
        with open(p, "rb") as fh:
            files.append({"path": rel, "content_base64": base64.b64encode(fh.read()).decode()})
sync = os.path.join(root, ".ax-sync")
base = open(sync).read().strip() if os.path.exists(sync) else None
req = {"message": msg, "files": files}
if base:
    req["base_commit"] = base
if force:
    req["force"] = True
body = json.dumps(req)
if len(body.encode()) > 3.5 * 1024 * 1024:
    sys.exit("오류: 올릴 파일이 너무 큽니다(3.5MB 초과). 큰 파일·생성물을 빼고 다시 시도하세요.")
open(out, "w").write(body)
print("  파일 %d개" % len(files))
PY
resp=$(api PUT "/tools/$id/source" "@$payload"); st=$(api_status)
case "$st" in
  200) ign=$(pyx -c 'import json,sys;print(", ".join(json.loads(sys.argv[1]).get("ignored",[])))' "$resp" 2>/dev/null || true)
       echo "  올림 완료(커밋 $(jget "$resp" commit | cut -c1-8))"
       jget "$resp" commit > "$dir/.ax-sync"   # 다음에 올릴 때 "내가 마지막으로 본 버전"으로 쓴다
       [ -z "$ign" ] || echo "  참고: 회사가 관리하는 파일은 반영되지 않았습니다: $ign" ;;
  409) if is_archived_resp "$st" "$resp"; then die "$(archived_message)"; fi
       if [ "$(jget "$resp" error)" = "source_changed" ]; then
         die "다른 곳(다른 컴퓨터·세션)에서 올린 변경이 있어서, 내 코드로 덮어쓰지 않았습니다. 서버에 있는 도구는 그대로 안전합니다. Claude에게 \"최신 소스 받아서 합쳐 줘\"라고 말하세요."
       fi
       die "$(explain_error "$st" "$resp")" ;;
  413) die "올릴 파일이 너무 큽니다(3.5MB 초과)." ;;
  403) die "이 도구를 고치거나 배포할 권한이 없습니다. 만든 사람에게 수정 권한을 요청하세요(사용 권한만으로는 올릴 수 없습니다)." ;;
  404) die "서버에 등록된 도구가 아니거나 내게 공유되지 않은 도구입니다. 내 도구면 먼저 ax-create $id 를 실행하고, 동료의 도구면 만든 사람에게 수정 권한을 요청하세요" ;;
  *) die "$(explain_error "$st" "$resp")" ;;
esac

echo "[3/4] 배포 요청"
resp=$(api POST "/tools/$id/deploy" ""); st=$(api_status)
if [ "$st" = "403" ]; then die "이 도구를 배포할 권한이 없습니다. 만든 사람에게 수정 권한을 요청하세요."; fi
if is_archived_resp "$st" "$resp"; then die "$(archived_message)"; fi
[ "$st" = "202" ] || [ "$st" = "200" ] || die "배포 요청 실패: $(explain_error "$st" "$resp")"
did=$(jget "$resp" deploy_id); [ -n "$did" ] || die "배포 번호를 받지 못했습니다: $resp"

echo "[4/4] 진행 상황 확인(최대 15분)"
last=""; end=$(( $(date +%s) + 900 ))
while [ "$(date +%s)" -lt "$end" ]; do
  resp=$(api GET "/tools/$id/deploys/$did"); st=$(api_status)
  if [ "$st" = "200" ]; then
    s=$(jget "$resp" status); det=$(jget "$resp" detail)
    [ "$s|$det" = "$last" ] || { echo "  [$s] $det"; last="$s|$det"; }
    case "$s" in
      done) link=$(jget "$resp" link); dg=$(jget "$resp" digest)
            echo; echo "배포가 끝났습니다."; [ -z "$dg" ] || echo "버전: $dg"
            if [ -z "$link" ]; then  # 서버에 반영되어 주소가 생길 때까지(보통 1~3분) 기다린다
              echo "서버에 반영하고 접속 주소를 준비하는 중입니다(보통 2~4분). 열리는 것을 확인한 뒤 알려 드립니다..."
              for _ in $(seq 1 54); do sleep 10; r=$(api GET "/tools/$id/link"); link=$(jget "$r" link); [ -z "$link" ] || break; done
            fi
            if [ -n "$link" ]; then echo; echo "접속 링크(열리는 것을 확인했습니다): $link"; else echo "아직 접속 주소가 열리지 않았습니다. 잠시 뒤(5분 안에) ax-deploy를 다시 실행하면 주소를 알려 드립니다."; fi
            exit 0 ;;
      failed) echo >&2; echo "배포에 실패했습니다. 아래 내용을 고친 뒤 다시 배포하세요." >&2; echo "$det" >&2
              # 한 번이라도 배포에 성공한 도구(상태 active)면 이전 버전이 그대로 열린다고 알려 준다.
              # 주소(/link)는 배포 여부와 상관없이 계산되므로 판단 기준으로 쓰지 않는다.
              r=$(api GET "/tools/$id"); tstate=$(jget "$r" status)
              echo >&2
              if [ "$tstate" = "active" ]; then
                prev=$(jget "$(api GET "/tools/$id/link")" link)
                echo "지금 쓰고 있는 도구는 이전 버전 그대로 열립니다${prev:+: $prev}" >&2
              else echo "이 도구는 아직 한 번도 배포에 성공하지 않아 열리는 주소가 없습니다. 고친 뒤 다시 배포하세요." >&2; fi
              exit 1 ;;
    esac
  elif [ "$st" = "401" ]; then die "$(explain_error 401 "$resp")"
  fi
  sleep "${AX_POLL_INTERVAL:-5}"
done
die "15분 안에 끝나지 않았습니다. 잠시 뒤 ax-deploy를 다시 실행하거나 상태를 확인하세요(배포 번호: $did)"
