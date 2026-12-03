#!/bin/zsh
# Finder starts Terminal without the developer shell's Python path.
set -u
cd -- "${0:A:h:h}" || exit 1
local_python=( "$PWD/.venv/bin/python3" )
typeset -a installed
installed=( /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3
  "$HOME"/.local/bin/python3.<->(N) "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
  "${commands[python3]:-/usr/bin/python3}" /usr/bin/python3 )
typeset -U installed
selected=''
fallback=''
for candidate in "${local_python[@]}" "${installed[@]}"; do
  [[ -x "$candidate" ]] || continue
  "$candidate" -B -c 'import sys, sqlite3; sys.exit(sys.version_info < (3, 9))' 2>/dev/null || continue
  [[ -n "$fallback" ]] || fallback="$candidate"
  if [[ "$candidate" == "${local_python[1]}" || ! -f main.py ]] || "$candidate" -B -c 'import pypdf' >/dev/null 2>&1; then
    selected="$candidate"
    break
  fi
done
selected="${selected:-$fallback}"
if [[ -z "$selected" ]]; then
  print -u2 '需要 Python 3.9 或更新版本。请安装 Python 3 后重新双击。'
  exit 1
fi
exec "$selected" -B tools/desktop.py "$@"
