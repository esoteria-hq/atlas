#!/usr/bin/env bash
# Keeps an agent's push behind the pre-push checks (.githooks/pre-push, scripts/check changed).
# A PreToolUse hook on Bash: it refuses a push with --no-verify (git takes a prefix, --no-veri),
# a command that points core.hooksPath anywhere but the clone's own .githooks or unsets it, and a
# push from a clone that carries the hook but hasn't switched it on. `git push -n` runs the hook, so
# it stays. Exit 2 refuses the command and shows the agent stderr.
set -uo pipefail

input=$(cat)
command=$(jq -r '.tool_input.command // empty' <<<"$input")
cwd=$(jq -r '.cwd // empty' <<<"$input")
[ -n "$command" ] || exit 0

refuse() {
  echo "Refused: $1 The pre-push hook runs the checks CI would fail on (scripts/check changed);" \
    "fix what it finds and push again." >&2
  exit 2
}

# Whether a core.hooksPath value is the clone at $2's own .githooks: as written, `.githooks`, or as
# a full path to the main checkout's .githooks, which Claude Code writes it out as whenever it
# makes a worktree. Both run the same pre-push hook.
ours() {
  local value=$1 dir=$2 common own
  [ "$value" = ".githooks" ] && return 0
  [ -n "$dir" ] && [ -d "$value" ] || return 1
  common=$(git -C "$dir" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) || return 1
  own=$(cd "$common/../.githooks" 2>/dev/null && pwd -P) || return 1
  [ "$(cd "$value" && pwd -P)" = "$own" ]
}

pushes=false
while IFS= read -r segment; do
  # `git stash push` sets work aside locally: no remote, no hook.
  if grep -Eq '(^|[[:space:]/])git([[:space:]]+[^[:space:]]+)*[[:space:]]+push([[:space:]]|$)' <<<"$segment" &&
    ! grep -Eq '[[:space:]]stash[[:space:]]+push([[:space:]]|$)' <<<"$segment"; then
    pushes=true
    if grep -Eq '[[:space:]]--no-veri(f|fy)?([[:space:]=]|$)' <<<"$segment"; then
      refuse "--no-verify skips the pre-push hook."
    fi
  fi
  # hk reads its skip lists from git config too (hk.skipHook, hk.skipSteps, …).
  if grep -Eq '(^|[[:space:]/])git([[:space:]]|$)' <<<"$segment" &&
    grep -Eiq '([[:space:]=]|^)hk\.[a-z]' <<<"$segment" &&
    ! grep -Eq '[[:space:]]--get' <<<"$segment"; then
    refuse "hk's settings in git config can skip the hooks (hk.pkl decides what they run)."
  fi
  if grep -Eiq 'hookspath' <<<"$segment"; then
    if grep -Eq '[[:space:]]--unset' <<<"$segment"; then
      refuse "unsetting core.hooksPath switches the pre-push hook off."
    fi
    value=$(grep -Eio 'hookspath([[:space:]]+|=)[^[:space:]]+' <<<"$segment" | head -1 |
      sed -E "s/^[^[:space:]=]+([[:space:]]+|=)//; s/[\"']//g")
    if [ -n "$value" ] && ! ours "$value" "$cwd"; then
      refuse "core.hooksPath must stay .githooks."
    fi
  fi
done < <(tr ';&|' '\n\n\n' <<<"$command")

if $pushes && [ -n "$cwd" ] && [ -d "$cwd" ]; then
  top=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null) || exit 0
  if [ -f "$top/.githooks/pre-push" ] &&
    ! ours "$(git -C "$top" config --get core.hooksPath)" "$top"; then
    refuse "this clone's hooks are off. Run \`git config core.hooksPath .githooks\` (the sync-main skill does it), then push again."
  fi
fi
exit 0
