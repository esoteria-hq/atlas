#!/usr/bin/env bash
# Formats the file an Edit or Write just touched, as scripts/check expects it: ruff format and
# import order for Python, `bun fmt` for the desktop. Reads the hook's JSON on stdin; skips quietly
# when the tool isn't installed in this worktree. Only safe fixes run: an unused-import fix here
# would delete an import the agent's next edit is about to use.
set -uo pipefail
cd "$(dirname "$0")/../.."

f=$(jq -r '.tool_input.file_path // .tool_response.filePath // empty')
[ -n "$f" ] && [ -f "$f" ] || exit 0
case "$f" in "$PWD"/*) ;; *) exit 0 ;; esac

case "$f" in
  *.py)
    [ -x .venv/bin/ruff ] || exit 0
    .venv/bin/ruff check --quiet --force-exclude --select I --fix -- "$f"
    .venv/bin/ruff format --quiet --force-exclude -- "$f"
    ;;
  */desktop/*.ts | */desktop/*.tsx | */desktop/*.mjs | */desktop/*.css)
    command -v bun >/dev/null || exit 0
    (cd desktop && bun fmt --log-level warn --ignore-unknown "$f")
    ;;
esac
exit 0
