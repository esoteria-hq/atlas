#!/usr/bin/env bash
# Run a single probe in a fresh profile, or the whole nightly suite.
set -euo pipefail
cd "$(dirname "$0")/../.."
V=${V:-node .claude/skills/verify-atlas/atlas-verify.mjs}
v() { echo "== $*" >&2; $V "$@"; }

if [[ ${1:-} == suite ]]; then
  status=0
  for probe in approvals chats routines; do
    infra/verify-linux/explore.sh "$probe" || status=$?
  done
  for regression in infra/verify-linux/regressions/*/trace.jsonl; do
    [[ -f $regression ]] || continue
    infra/verify-linux/explore.sh --reproduce "${regression%/*}" || status=$?
  done
  log=$(mktemp)
  trap 'rm -f "$log"' EXIT
  if infra/verify-linux/explore.sh | tee "$log"; then
    exit "$status"
  else
    status=$?
  fi
  trace=$(sed -n 's/^trace: //p' "$log")
  if [[ $status == 2 && -n $trace ]]; then
    infra/verify-linux/explore.sh --reproduce "$trace" || echo "replay: exited $?"
  fi
  exit "$status"
fi

trap '$V down >/dev/null 2>&1 || true' EXIT
v up --fixture productivity ${NO_BUILD:+--no-build}
v doctor
v fixture connect >/dev/null
v seed
case ${1:-} in
  "") v explore --time-limit "${EXPLORE_TIME:-10m}" ;;
  --reproduce) v explore --reproduce "${2:?pass a trace directory}" ;;
  *) v explore-case "$1" ;;
esac
