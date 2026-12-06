#!/bin/bash
# Installs, updates or removes a Self-hosted Atlas on this Mac or Linux computer in one command
# (docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md):
#
#   curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash
#   curl -fsSL …/install.sh | bash -s -- --from ~/code/atlas --cloud-computer docker
#
# It never asks anything, so a program (the Mac app's first launch) can run it as a person does.
# On Linux with no systemd user session (a container, WSL without systemd) it starts the engine
# and Atlas's Chrome itself, and `atlas-service start` in its folder starts them after a restart.
# Running it again updates the code and its packages and restarts the engine; the profile's data
# and keys are never replaced. Written for macOS's /bin/bash 3.2 and both BSD and GNU tools.
#
# Exit codes: 0 done; 1 a step failed (its lines are in install.log); 2 a flag it doesn't know;
# 3 a program it needs is missing; 4 this computer isn't one it supports; 5 another install is
# running; 6 the code, or this installer's own steps, couldn't be fetched; 7 its packages couldn't
# be installed; 8 the engine didn't start or answer; 9 installed and running, but the cloud
# computer asked for didn't start; 10 installed and running, but Atlas's Chrome didn't start.
#
# With --machine, every line on stdout is tab-separated, its first field its kind:
#   step <id> <words> | note <words> | next <words> | done <engine address> |
#   failed <code> <words> [<a command that fixes it, for the user to run>]
#
# Its steps are in install-unix/ beside it, a file per topic. Run from a file (the app's copy in
# its resources, a checkout, the Docker image's start, which reads it with `.`) it reads them
# there. Piped (curl | bash) it has no folder: it looks up the commit main is on once and runs
# install.sh from that commit, which reads its steps and the code at it, while GitHub's copy of
# main's install.sh may be minutes older. ATLAS_INSTALL_PARTS names another folder or https://
# address for the steps
# (docs/adr/2026-12-05-the-mac-and-linux-installer-is-split-by-topic-and-a-piped-one-fetches-its-steps.md).

# Its steps, in the order it loads them.
INSTALL_PARTS="common system code profile services processes chrome chrome-problems app main"
ATLAS_REPOSITORY=https://github.com/esoteria-hq/atlas
ATLAS_FILES=https://raw.githubusercontent.com/esoteria-hq/atlas

# Ends 6 saying why its steps couldn't be loaded ($1), as fail says it once they are: on a failed
# line when the run's flags (the rest) hold --machine.
parts_failed() {
  parts_why=$1
  shift
  for parts_flag in "$@"; do
    if [ "$parts_flag" = --machine ]; then
      printf 'failed\t6\t%s\n' "$parts_why"
      exit 6
    fi
  done
  printf 'Atlas install: %s\n' "$parts_why" >&2
  exit 6
}

# curl for every download, its steps' too: over https alone, so no redirect can send it to plain
# http, where anything on the way could change what it gets.
download() { curl --proto =https --proto-redir =https "$@"; }

# What address $1 serves, in parts_text with each NUL a newline, or why not in parts_problem.
parts_fetch() {
  parts_said=$(mktemp "${TMPDIR:-/tmp}/atlas-install.XXXXXX") || {
    parts_problem="couldn't make a temporary file"
    return 1
  }
  parts_text=$(set -o pipefail; download -fsSL --show-error --retry 3 "$1" 2>"$parts_said" | tr '\000' '\n')
  parts_got=$?
  parts_problem=$(tail -n 1 "$parts_said")
  parts_problem=${parts_problem%.}
  rm -f "$parts_said"
  [ -n "$parts_problem" ] || parts_problem="curl ended $parts_got"
  return "$parts_got"
}

# Looks up the commit Atlas's main branch is on, once, from GitHub's git endpoint (info/refs, which
# needs no token and has no rate limit), and runs install.sh at that commit in this one's place,
# given the commit as --pasted-at: what GitHub serves for main's install.sh by name can be minutes
# older than main. The branch's name is matched case and all: anyone who can push could make a
# MAIN, which GitHub lists first. The first ref's name ends in a NUL, before what GitHub can do.
# Its arguments are the run's flags.
run_at_main() {
  parts_at="$ATLAS_REPOSITORY.git/info/refs?service=git-upload-pack"
  parts_doing="couldn't find the commit Atlas's main branch is on at $parts_at"
  parts_fetch "$parts_at" || parts_failed "$parts_doing: $parts_problem." "$@"
  parts_commit=$(printf '%s\n' "$parts_text" |
    LC_ALL=C sed -n 's/^.*\([0123456789abcdef]\{40\}\) refs\/heads\/main$/\1/p' | head -n 1)
  [ -n "$parts_commit" ] || parts_failed "$parts_doing: GitHub's reply doesn't name it." "$@"
  parts_at="$ATLAS_FILES/$parts_commit/scripts/install.sh"
  parts_fetch "$parts_at" || parts_failed "couldn't fetch install.sh from $parts_at: $parts_problem." "$@"
  exec "$BASH" -c "$parts_text" install.sh --pasted-at "$parts_commit" "$@"
}

# Loads its steps into this shell: from ATLAS_INSTALL_PARTS when it names a folder or an https://
# address, else from install-unix/ beside file $1, else (piped) at commit $2, or with none at
# main's (run_at_main). The rest are the run's flags.
load_parts() {
  parts_file=$1
  parts_pinned=$2
  shift 2
  if [ -n "${ATLAS_INSTALL_PARTS:-}" ]; then
    parts_at=$ATLAS_INSTALL_PARTS
    case "$parts_at" in
      https://*) ;;
      *://*) parts_failed "won't read its own steps from $parts_at: ATLAS_INSTALL_PARTS takes an https:// address or a folder." "$@" ;;
    esac
  elif [ -n "$parts_file" ]; then
    parts_at="$(dirname "$parts_file")/install-unix"
  elif [ -n "$parts_pinned" ]; then
    parts_at="$ATLAS_FILES/$parts_pinned/scripts/install-unix"
  else
    run_at_main "$@"
  fi
  for parts_name in $INSTALL_PARTS; do
    parts_doing="couldn't read its own steps from $parts_at ($parts_name.sh)"
    case "$parts_at" in
      *://*)
        parts_fetch "$parts_at/$parts_name.sh" || parts_failed "$parts_doing: $parts_problem." "$@"
        eval "$parts_text"
        ;;
      *)
        [ -f "$parts_at/$parts_name.sh" ] || parts_failed "$parts_doing: there is no such file." "$@"
        # shellcheck source=/dev/null
        . "$parts_at/$parts_name.sh"
        ;;
    esac
  done
}

# Everything above is only definitions, and bash runs this last command only once it has read all
# of it, so a download cut short runs nothing. Read with `.`, as the Docker image's start reads it
# for its steps (scripts/docker/start.sh), it loads them and runs nothing either. A copy with no
# file takes the commit it was fetched at as its first two arguments (--pasted-at <commit>, from
# run_at_main), which a copy run from a file never does.
{
  install_file=${BASH_SOURCE[0]:-}
  [ -f "$install_file" ] || install_file=""
  pasted_commit=""
  if [ -z "$install_file" ] && [ "${1:-}" = --pasted-at ]; then
    case "${2:-}" in
      *[!0123456789abcdef]*) ;;
      *) if [ "${#2}" = 40 ]; then pasted_commit=$2 && shift 2; fi ;;
    esac
  fi
  load_parts "$install_file" "$pasted_commit" "$@"
  set -u
  set -o pipefail
  return 0 2>/dev/null || main "$@"
}
