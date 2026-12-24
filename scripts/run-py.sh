#!/usr/bin/env bash
# 플러그인 파이썬 스크립트를 운영체제에 상관없이 실행한다.
# 사용: bash run-py.sh <scripts 폴더 안의 .py 파일 이름> [인자...]   (예: bash run-py.sh ax-tool.py check 폴더)
# 안내문·훅은 python3 를 직접 쓰지 않고 이 파일을 거친다(Windows에는 python3 라는 명령이 없는 경우가 많다).
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$here/env.sh"
. "$here/py-find.sh"
script="${1:-}"; [ -n "$script" ] || { echo "사용법: bash run-py.sh <파일.py> [인자...]" >&2; exit 2; }
shift
if [ "$script" = "ax-tool.py" ] && [ "${1:-}" = "hook" ]; then
  # 세션 시작 알림은 파이썬이 없으면 아무 말 없이 끝낸다(오류 문구로 직원의 세션을 방해하지 않는다).
  find_py >/dev/null 2>&1 || exit 0
else
  find_py || exit 1
fi
# 사용자가 직접 입력(비밀번호 등)하는 스크립트도 있으니 exec로 그대로 넘긴다.
exec $PY_CMD "$here/$script" "$@"
