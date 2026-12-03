#!/usr/bin/env bash
# Five report runs of each of two code states, alternating (A, B, A, B, ...), into
# results/<label>-report-<n> for each, so both see the same load.
#   .scratch/trace-work-speed/run_alternating.sh <seeded folder> <label A> <checkout A> <label B> <checkout B> [runs]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
seeded=$1 label_a=$2 repo_a=$3 label_b=$4 repo_b=$5 runs=${6:-5}
for n in $(seq 1 "$runs"); do
  for side in a b; do
    if [ "$side" = a ]; then label=$label_a repo=$repo_a; else label=$label_b repo=$repo_b; fi
    echo "$(date +%T) $label report $n (load $(cut -d' ' -f1-3 /proc/loadavg))"
    BENCH_REPO=$repo uv run python "$here/bench.py" report "$seeded/chats" "$here/results/$label-report-$n"
  done
done
