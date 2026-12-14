# 공통 도우미. 비밀값은 여기에 두지 않는다. 토큰은 ax-login.py가 ~/.ax/credentials 에 저장한 것을 쓴다.
AX_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
die() { echo "오류: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null || die "$1 이(가) 필요합니다"; }
valid_tool_id() { [[ "$1" =~ ^ax-[a-z0-9-]{2,40}$ ]] || die "tool_id는 'ax-'로 시작하는 소문자·숫자·하이픈 3~43자여야 합니다: $1"; }
need curl
. "$(dirname "${BASH_SOURCE[0]}")/py-find.sh"
find_py || exit 1
# 파이썬 실행 도우미. Windows의 파이썬은 줄 끝에 \r 을 붙여 출력하므로 지운다(값 비교·헤더가 깨지지 않게). 종료 코드는 파이썬의 것을 그대로 돌려준다.
pyx() { local rc; $PY_CMD "$@" | tr -d '\r'; rc=${PIPESTATUS[0]}; return "$rc"; }

# 서버 주소: 환경 변수 AX_API_URL이 우선, 없으면 .claude-plugin/config.json 의 api_url
if [ -z "${AX_API_URL:-}" ]; then
  AX_API_URL="$(pyx -c 'import json,sys;print(json.load(open(sys.argv[1])).get("api_url",""))' "$AX_ROOT/.claude-plugin/config.json" 2>/dev/null || true)"
fi
AX_API_URL="${AX_API_URL%/}"
[ -n "$AX_API_URL" ] || die "서버 주소가 아직 설정되지 않았습니다. 플러그인을 최신 버전으로 업데이트해 보세요(/plugin). 계속되면 플랫폼 담당자에게 알려 주세요."

# 토큰: AX_API_TOKEN 환경 변수 > ax-login.py 저장분(만료 임박 시 자동 갱신)
AX_TOKEN="$(pyx "$AX_ROOT/scripts/ax-login.py" --token 2>/dev/null || true)"
[ -n "$AX_TOKEN" ] || die "로그인이 필요합니다. ax-login을 실행하세요 (bash \"$AX_ROOT/scripts/run-py.sh\" ax-login.py)"

API_STATUS_FILE="$(mktemp)"
trap 'rm -f "$API_STATUS_FILE"' EXIT
# api METHOD PATH [JSON본문 또는 @파일] [추가 curl 인자...]  → 본문 출력, HTTP 상태는 api_status로 읽는다
api() {
  local method="$1" path="$2" body="${3:-}"; shift 3 2>/dev/null || shift $#
  local out; out=$(mktemp)
  local args=(-s -m "${AX_API_TIMEOUT:-60}" -o "$out" -w '%{http_code}' -X "$method" "$AX_API_URL$path"
              -H "Authorization: Bearer $AX_TOKEN" -H 'Content-Type: application/json')
  [ -n "$body" ] && args+=(--data-binary "$body")
  curl "${args[@]}" "$@" > "$API_STATUS_FILE" 2>/dev/null || echo 000 > "$API_STATUS_FILE"
  cat "$out"; rm -f "$out"
}
api_status() { cat "$API_STATUS_FILE"; }
# JSON에서 값 꺼내기: jget '<json>' 'a.b'
jget() { pyx -c 'import json,sys
try:
    d=json.loads(sys.argv[1])
    for k in sys.argv[2].split("."):
        d=d.get(k) if isinstance(d,dict) else None
    print("" if d is None else d)
except Exception:
    print("")' "$1" "$2"; }
# 서버 오류 안내(공통): explain_error 상태 본문
explain_error() {
  case "$1" in
    401) echo "로그인이 필요합니다. ax-login을 실행하세요" ;;
    000) echo "서버에 연결하지 못했습니다. 인터넷 연결을 확인하세요" ;;
    *) echo "서버 응답($1): $2" ;;
  esac
}

# 도구 개수 한도 안내(공통): limit_message <서버 본문>. 몇 개까지인지는 서버가 알려 준 값을 쓰고, 없으면 숫자 없이 안내한다.
limit_message() {
  local per mine which hint; per=$(jget "$1" per_user); [ -n "$per" ] || per=$(jget "$1" limits.per_user)
  mine=$(jget "$1" mine); which=$(jget "$1" which); hint=$(jget "$1" hint)
  if [ "$which" = "dept" ] && [ -n "$hint" ]; then echo "$hint"; return; fi   # 부서 한도는 서버 안내를 그대로
  if [ -n "$per" ]; then
    echo "도구는 한 사람이 ${per}개까지 만들 수 있고, 지금 ${mine:-$per}개를 쓰고 있어 더 만들 수 없습니다. 쓰지 않는 도구를 보관하면 개수에서 빠집니다(ax-archive 로 \"내 도구 목록 보여 줘\" → \"○○ 보관해 줘\"). 보관해도 데이터는 남습니다."
  elif [ -n "$hint" ]; then echo "$hint"
  else
    echo "만들 수 있는 도구 개수 한도에 닿았습니다. 쓰지 않는 도구를 보관하면 개수에서 빠집니다(ax-archive 로 \"내 도구 목록 보여 줘\" → \"○○ 보관해 줘\"). 보관해도 데이터는 남습니다."
  fi
}
# 보관된 도구 안내(공통)
archived_message() { echo "보관된 도구라서 쓸 수 없습니다. 만든 사람이 ax-archive 로 보관을 해제한 뒤 다시 시도하세요(보관해도 데이터는 남아 있습니다)."; }
# 서버가 보관된 도구라고 답했는지: is_archived_resp <상태> <본문>
is_archived_resp() { [ "$1" = "410" ] || [ "$(jget "$2" error)" = "tool_archived" ] || [ "$(jget "$2" error)" = "archived" ]; }
