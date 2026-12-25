#!/usr/bin/env bash
# Keeps an agent from ending a turn in which it changed the branch on a change that fails the
# checks a push would run. Two hooks call it:
#   UserPromptSubmit (`turn-start`): notes the tree's fingerprint as the turn begins.
#   Stop: when the tree differs from that note and from origin/main, runs `scripts/check changed`
#   (the pre-push checks, bounded to the changed files and their tests, one run at a time per
#   clone) and exits 2 with the failures, which sends the agent back to fix them. When checks pass
#   and product code changed with no newer verify-atlas run under .verify/, emits a non-blocking
#   systemMessage warning.
# A turn that changed nothing is never sent back, so an agent asked a question or asked to verify
# doesn't start fixing someone else's change. A tree that passed isn't checked again. After three
# failed checks in a row in one session the turn ends with a note, and a check that runs past
# ATLAS_STOP_CHECK_LIMIT seconds (default 480, under the hook's 600) is stopped and the turn ends
# with a note: neither holds the session. ATLAS_STOP_CHECK=off skips it for a session.
set -uo pipefail

[ "${ATLAS_STOP_CHECK:-on}" = off ] && exit 0
mode=${1:-stop}
input=$(cat)
cwd=$(jq -r '.cwd // empty' <<<"$input")
session=$(jq -r '.session_id // "none"' <<<"$input" | tr -cd 'A-Za-z0-9_-')
[ -n "$cwd" ] && [ -d "$cwd" ] || exit 0
top=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null) || exit 0
cd "$top" || exit 0
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_PREFIX
state=$(git rev-parse --git-path atlas-stop-check)
mkdir -p "$state"

# The tree's fingerprint: the commit, the uncommitted diff and the untracked files' contents.
fingerprint() {
  {
    git rev-parse HEAD
    git diff HEAD --binary
    git ls-files --others --exclude-standard
    git ls-files --others --exclude-standard -z | xargs -0 git hash-object --
  } | git hash-object --stdin
}

note() {
  jq -n --arg m "$1" '{systemMessage: $m}'
  exit 0
}

warn_if_unverified() {
  if [ -f scripts/check_pr_evidence.py ] && command -v python3 >/dev/null; then
    warning=$(python3 scripts/check_pr_evidence.py --warn-unverified 2>/dev/null || true)
    [ -n "$warning" ] && note "$warning"
  fi
}

key=$(fingerprint)
if [ "$mode" = turn-start ]; then
  echo "$key" >"$state/turn-$session"
  exit 0
fi

[ -x scripts/check ] && command -v uv >/dev/null || exit 0
# Nothing to check when this turn changed nothing, or the branch carries no change.
[ "$(cat "$state/turn-$session" 2>/dev/null)" = "$key" ] && exit 0
base=$(git merge-base HEAD origin/main 2>/dev/null) || exit 0
if [ "$(git rev-parse HEAD)" = "$base" ] && [ -z "$(git status --porcelain --untracked-files=normal)" ]; then
  exit 0
fi
if [ -f "$state/passed-$key" ]; then
  warn_if_unverified
  exit 0
fi

fails=$(cat "$state/fails-$session" 2>/dev/null || echo 0)
[ "$fails" -ge 3 ] &&
  note "The changed-files checks failed three times in a row this session; stopped sending the agent back. Run scripts/check changed to see them."

log="$state/last-$session.log"
limit=${ATLAS_STOP_CHECK_LIMIT:-480}
set -m
scripts/check changed >"$log" 2>&1 &
check=$!
set +m
trap 'kill -TERM -- -"$check" 2>/dev/null' EXIT
waited=0
while kill -0 "$check" 2>/dev/null; do
  if [ "$waited" -ge "$limit" ]; then
    kill -TERM -- -"$check" 2>/dev/null
    note "The changed-files checks ran past ${limit}s (another worktree may hold the check lock); the turn ends unchecked. The push still runs them."
  fi
  sleep 1
  waited=$((waited + 1))
done
wait "$check"
status=$?
trap - EXIT

if [ "$status" -eq 0 ]; then
  rm -f "$state"/passed-* "$state/fails-$session"
  touch "$state/passed-$key"
  warn_if_unverified
  exit 0
fi
echo $((fails + 1)) >"$state/fails-$session"
{
  echo "scripts/check changed fails on the change this turn made (failure $((fails + 1)) of 3 in a row)."
  echo "Fix what it finds before ending the turn; the full output is in $log."
  tail -n 60 "$log"
} >&2
exit 2
