#!/usr/bin/env bash
# Five runs of each case, alternating (report, copy, report, ...), into results/<label>-<case>-<n>.
#   .scratch/trace-work-speed/run_all.sh <label> <seeded folder holding chats/ and backlog/> [cases]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
label=$1 seeded=$2 cases=${3:-"report copy"}
for n in 1 2 3 4 5; do
  for case in $cases; do
    home=$seeded/chats
    [ "$case" = copy ] && home=$seeded/backlog
    echo "$(date +%T) $label $case $n (load $(cut -d' ' -f1 /proc/loadavg))"
    uv run python "$here/bench.py" "$case" "$home" "$here/results/$label-$case-$n"
  done
done
