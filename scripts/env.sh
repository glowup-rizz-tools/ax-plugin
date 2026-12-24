# Aside 의 터미널은 플러그인 위치도, 직접 설치한 프로그램(gh, railway, pnpm)의 경로도 넘겨주지 않는다. 둘 다 채운다.
# 이 파일은 source 해서 쓴다: . "<플러그인 폴더>/scripts/env.sh"
CLAUDE_PLUGIN_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
# Aside 의 npm 은 전역 설치를 PATH 에 없는 Aside 폴더 안에 한다. ~/.local 로 돌리고, 오래된 pnpm 보다 먼저 잡히게 앞에 둔다.
ax_npm="$(command -v npm || true)" ax_first=
case "$ax_npm" in
  */.aside/*) export NPM_CONFIG_PREFIX="$HOME/.local"; ax_first="${ax_npm%/*}:$HOME/.local/bin:$HOME/.aside/runtime/home/.local/bin:" ;;
  *) if [ -x "$HOME/.local/bin/pnpm" ]; then ax_first="$HOME/.local/bin:"; fi ;;
esac
case "$PATH" in "$ax_first"*) ;; *) PATH="$ax_first$PATH" ;; esac
for ax_dir in "$HOME/.local/bin" /opt/homebrew/bin /usr/local/bin "$HOME/Library/pnpm" "$HOME/Library/pnpm/bin" "$HOME/.railway/bin" "$HOME/.aside/runtime/home/.local/bin"; do
  case ":$PATH:" in *":$ax_dir:"*) ;; *) if [ -d "$ax_dir" ]; then PATH="$PATH:$ax_dir"; fi ;; esac
done
unset ax_dir ax_npm ax_first
export CLAUDE_PLUGIN_ROOT PATH
