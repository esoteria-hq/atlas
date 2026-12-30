#!/usr/bin/env bash
# The one way to run the Python tests: no real credentials, fixed clock zone and hash seed.
#
#   scripts/test.sh <test files or folders> [pytest options]
#   scripts/test.sh --all [pytest options]     the whole suite (CI's job; scripts/check uses it)
#
# Without --all at least one named test path must exist, so a file list the shell dropped or
# mangled stops here instead of falling through to the whole suite.
#
# Files whose recorded times add up run in several processes (scripts/test_workers.py); -n 0 keeps
# them in one, and -n <number> chooses.
set -euo pipefail
cd "$(dirname "$0")/.."

all=false
args=()
paths=0
missing=()
for arg in "$@"; do
  case "$arg" in
    --all) all=true; continue ;;
    -*) ;;
    *::* | *.py | */*)
      if [ -e "${arg%%::*}" ]; then paths=$((paths + 1)); else missing+=("$arg"); fi
      ;;
  esac
  args+=("$arg")
done

if [ ${#missing[@]} -gt 0 ]; then
  printf 'test.sh: no such test path: %s\n' "${missing[@]}" >&2
  echo "test.sh: pass each path as its own argument (zsh doesn't split \$VAR; use \${=VAR})" >&2
  exit 2
fi
if ! $all && [ "$paths" -eq 0 ]; then
  echo "test.sh: name the test files or folders to run, e.g. scripts/test.sh tests/api/test_x.py" >&2
  echo "test.sh: the whole suite is CI's; --all runs it anyway" >&2
  exit 2
fi

worker_args=(${args[@]+"${args[@]}"})
if $all && [ "$paths" -eq 0 ]; then
  worker_args=(tests ${worker_args[@]+"${worker_args[@]}"})
fi
workers=$(python3 scripts/test_workers.py ${worker_args[@]+"${worker_args[@]}"})
if [ "$workers" -gt 1 ]; then
  echo "test.sh: $workers processes (-n 0 for one)" >&2
  args+=(-n "$workers")
fi

exec env -u OPENAI_API_KEY -u MOONSHOT_API_KEY -u DEEPSEEK_API_KEY -u DEEPGRAM_API_KEY -u TAVILY_API_KEY -u TYPESAFE_API_KEY TZ=UTC PYTHONHASHSEED=0 uv run pytest ${args[@]+"${args[@]}"}
