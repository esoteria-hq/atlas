#!/usr/bin/env bash
# Read-only worktree audit. Lists every git worktree of the repo with its size, age, merge state,
# uncommitted work, push and PR state, and the last Claude Code session started in it, and
# suggests a bucket. It never deletes anything: removal is the developer's call, path by path
# (poteto-mode's Worktree cleanup playbook).
#
# Usage: worktree-audit.sh [-b|--base <ref>] [repo-path]
#   repo-path defaults to the current repo; -b sets the ref MERGED is checked against
#   (default origin/main).
set -u

base="origin/main"
while [ $# -gt 0 ]; do
	case "$1" in
	-b|--base) [ $# -ge 2 ] || { echo "error: $1 needs a ref" >&2; exit 2; }; base="$2"; shift 2 ;;
	-h|--help) sed -n '2,/^set -u/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
	-*) echo "error: unknown option: $1" >&2; exit 2 ;;
	*) break ;;
	esac
done

repo="${1:-$(git rev-parse --show-toplevel 2>/dev/null)}"
[ -z "$repo" ] && { echo "error: not in a git repo; pass a repo path" >&2; exit 1; }
cd "$repo" || exit 1

case "$base" in
origin/*) git fetch origin "+refs/heads/${base#origin/}:refs/remotes/$base" --quiet 2>/dev/null \
	|| echo "warn: could not fetch $base; MERGED may be stale" >&2 ;;
esac
git rev-parse --verify --quiet "$base^{commit}" >/dev/null || { echo "error: base ref not found: $base" >&2; exit 1; }

# The first entry is the main checkout; it is never a candidate.
main_wt=$(git worktree list --porcelain | awk '/^worktree /{print substr($0, 10); exit}')

prs=$(mktemp)
trap 'rm -f "$prs"' EXIT
gh pr list --state all --limit 1000 --json number,state,headRefName \
	--jq '[.[] | {number, state: (.state | ascii_downcase), head: .headRefName}]' > "$prs" 2>/dev/null
[ -s "$prs" ] || echo "[]" > "$prs"

now=$(date +%s)
echo "# base: $base"
printf "SIZE\tAGE\tMERGED\tDIRTY\tREMOTE\tPR\tLAST_SESSION\tBUCKET\tWORKTREE\n"

# One line per worktree: its path, then "locked" when it is locked.
git worktree list --porcelain | awk '
	/^worktree / { if (p != "") print p "\t" l; p = substr($0, 10); l = "" }
	/^locked/ { l = "locked" }
	END { if (p != "") print p "\t" l }' | while IFS=$'\t' read -r wt locked; do
	[ "$wt" = "$main_wt" ] && continue
	[ -d "$wt" ] || { printf -- "-\t-\t-\t-\t-\t-\t-\tmissing\t%s\n" "$wt"; continue; }

	size=$(du -sh "$wt" 2>/dev/null | awk '{print $1}')
	head=$(git -C "$wt" rev-parse HEAD 2>/dev/null)
	head_ts=$(git -C "$wt" log -1 --format=%ct HEAD 2>/dev/null || echo 0)
	age="$(( (now - head_ts) / 86400 ))d"

	git merge-base --is-ancestor "$head" "$base" 2>/dev/null && merged=YES || merged=no

	# Tracked edits are work in progress; untracked files alone are scratch.
	porcelain=$(git -C "$wt" status --porcelain 2>/dev/null)
	if [ -z "$porcelain" ]; then dirty=clean
	elif printf '%s\n' "$porcelain" | grep -qv '^??'; then
		dirty="wip:$(printf '%s\n' "$porcelain" | grep -cv '^??')"
	else dirty="scratch:$(printf '%s\n' "$porcelain" | grep -c '^??')"; fi

	branch=$(git -C "$wt" symbolic-ref --quiet --short HEAD 2>/dev/null || echo "")
	if [ -z "$branch" ]; then remote=detached
	elif git -C "$wt" show-ref --verify --quiet "refs/remotes/origin/$branch"; then
		ahead=$(git -C "$wt" rev-list --count "origin/$branch..HEAD")
		behind=$(git -C "$wt" rev-list --count "HEAD..origin/$branch")
		if [ "$ahead" -gt 0 ]; then remote="ahead$ahead"
		elif [ "$behind" -gt 0 ]; then remote="behind$behind"
		else remote=pushed; fi
	else remote=no-remote; fi

	pr="-"
	[ -n "$branch" ] && pr=$(jq -r --arg b "$branch" \
		'[.[] | select(.head == $b)][0] // empty | "#\(.number)/\(.state)"' "$prs")
	[ -z "$pr" ] && pr="-"

	# Claude Code keeps a session started in a folder under ~/.claude/projects/<slug>, the path
	# with each "/" and "." turned into "-". Sessions from other tools are not seen here.
	slug=$(printf '%s' "$wt" | tr '/.' '--')
	last="-"; last_ts=0
	newest=$(ls -t "$HOME/.claude/projects/$slug"/*.jsonl 2>/dev/null | head -1)
	if [ -n "$newest" ]; then
		last_ts=$(stat -f %m "$newest" 2>/dev/null || stat -c %Y "$newest")
		last=$(date -r "$last_ts" +%Y-%m-%d 2>/dev/null || date -d "@$last_ts" +%Y-%m-%d)
	fi
	recent=no
	[ "$last_ts" -gt 0 ] && [ $(( (now - last_ts) / 86400 )) -le 4 ] && recent=yes

	if [ "$locked" = locked ]; then bucket=hold-locked
	else case "$dirty" in wip:*) bucket=hold-wip ;; *)
		case "$pr" in */open) bucket=hold-open-pr ;; *)
			if [ "$recent" = yes ]; then bucket=check-recent-session
			elif [ "$merged" = YES ] || [ "$pr" != "-" ]; then bucket=likely-done
			else bucket=review; fi ;;
		esac ;;
	esac; fi

	printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n" \
		"$size" "$age" "$merged" "$dirty" "$remote" "$pr" "$last" "$bucket" "$wt"
done | sort -t$'\t' -k1,1 -rh
