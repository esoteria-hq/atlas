# `code_advisor_fusion`: does Writer + Critic Fusion Pairing beat single-model Atlas Code?

Benchmarks the real Atlas Code harness (`Agent` + `CodeRead`, `CodeEdit`, `CodeWrite`, `CodeGrep`,
`CodeGlob`, `CodeShell`, `CodeScript`, and `CodeAdvisor`) on 8 self-contained git-repository
engineering tasks with hidden `pytest` acceptance tests.

Each task starts as a real git repository with subtle bugs and partial visible tests. Hidden tests
never enter the workspace while the agent runs; the harness applies and executes them after the
turn finishes.

## Metrics recorded

- **Pass rate (%)**: fraction of tasks passing all hidden tests.
- **Cost per task ($)**: real USD recorded in Atlas's `usage` table (writer + advisor combined).
- **Prompt cache hit rate (%)**: `cached_input_tokens / input_tokens`.
- **Advisor calls & phases**: total `CodeAdvisor` consultations broken down by `plan`, `working`,
  and `verify`.
- **Wall-clock time (s)**: end-to-end task runtime.

## Running

Verify the entire harness, git fixtures, hidden tests, and comparison report offline at $0 cost:

```sh
PYTHONPATH=. uv run python evals/code_advisor_fusion/run.py --mode compare --dry-run
```

Run a real live-model A/B comparison (uses keys from environment or `~/.atlas/keys.env`):

```sh
PYTHONPATH=. uv run python evals/code_advisor_fusion/run.py \
  --mode compare \
  --writer-model deepseek-flash \
  --advisor-model gpt-6-luna \
  --advisor-effort max \
  --save
```

Use `--advisor-model auto` to exercise smart cross-family Fusion Pairing resolution.
Pass `--tasks interval_merge_boundaries,semver_prerelease_sort` to run a subset.
