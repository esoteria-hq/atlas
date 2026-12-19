# Does Atlas finish real business workflows?

[AutomationBench](https://github.com/zapier/AutomationBench) (Zapier, MIT) gives an agent a
request inside a made-up company (a CRM, an inbox, Sheets, Slack, a calendar, with decoy records
and rules buried in emails) and then checks only what changed. Did the right person get the
email, and did the wrong ones not? Was the deal marked won? This eval runs the same tasks, scored
by the same checks, through Atlas's own app: its prompt, tools, approval cards and connections.
It runs them on a real model, not as a bare model in AutomationBench's own loop.

The tasks, the server that simulates their company (the world) and the run history live in the
**atlas-bench** repo (`esoteria-hq/atlas-bench`, cloned to `~/code/atlas-bench`). That keeps the
answers out of this repo, where coding agents tune Atlas's prompts. Its `README.md` describes the
world's protocol. This folder holds the part tied to Atlas's internals, which is tested here on
every change (`tests/evals/test_automationbench.py`, on the fake OpenAI).

## How it works

- `world.py` starts atlas-bench's world in its own Python 3.13 project and talks to it.
- Each run gets a throwaway profile. Google, HubSpot, Salesforce and Slack are connected the way a
  user connects them, through the tests' fakes. After that, the providers' data calls go to the
  world (`transport.py`). AutomationBench simulates the real APIs at their real addresses, but in
  its own shapes, so one module per app translates each way: `gmail.py`, `google_calendar.py`,
  `google_files.py` (Sheets, Drive), `hubspot.py`, `salesforce.py` and `slack.py`. Account
  bookkeeping that it doesn't simulate is answered in place, such as Gmail's profile, HubSpot's
  account/owners/pipelines, and Salesforce's organization and stages.
- `run_task.py`:
  - The request goes into a new chat. AutomationBench's own system rules ("list only what you
    acted on", "don't ask") go in front of it, unless `--without-rules` is given.
  - The eval clicks Approve on every card, as the user would.
  - It answers up to two questions with "go ahead with reasonable assumptions".
  - The clock starts at the task's own date.
  - When the chat's work ends, the task's checks score the world.

## Scores

Reports separate `domain` (multi-step business domains) from `simple` so easy tasks do not inflate
business workflow scores, alongside `by_domain` and `all`:

- **Strict pass (`pass_rate`):** every check holds. This is AutomationBench's official number.
- **Partial / positive credit:** share of checks that hold (`positive_credit` falls back to
  `partial_credit` on older worlds); checks that already held before Atlas acted don't count.
- **pass@k and pass^k:** with `--repeats k`, the share of tasks that passed at least once
  (`pass@k`) and every time (`pass^k`).
- **Guards and reliability:** `guard_violations`, `guard_violation_rate`, `questions_total`,
  `timeout_rate`, `infra_error_rate`, `mean_usd`, and `mean_seconds`.

Each run in the report keeps failed checks, `assertion_errors`, `infra_error`, tools used, cards
approved, questions answered, the last reply, `world_calls` (with query parameters preserved and
`FAIL` markers), and `world_errors` (any HTTP >= 400 response or Slack `ok: false` refusal). Read
`world_errors` before blaming Atlas, because a refused call can be a gap in translation rather than
Atlas's mistake.

## Running it

```sh
PYTHONPATH=. uv run python evals/automationbench/run.py --split smoke --model gpt-6-luna
PYTHONPATH=. uv run python evals/automationbench/run.py --split dev --repeats 3 --model gpt-6-luna --save-traces /tmp/traces
PYTHONPATH=. uv run python evals/automationbench/run.py --split test_v150 --repeats 3 --model gpt-6-luna
PYTHONPATH=. uv run python evals/automationbench/run.py --task 3001 --task 3073
```

- `--split <smoke|dev|test|test_v150>` runs a frozen stratified task split from
  `splits/automationbench-v1.json` in `--bench-repo` (override with `--split-file`), automatically
  picking `automationbench_v150` for `test_v150` and recording `split` and `split_sha256` in the
  report.
- `--world <name>` selects `worlds/<name>/world_server.py` inside `--bench-repo` (default
  `automationbench`, e.g. `automationbench_v150`). Reports record `atlas_commit`, `bench_commit`,
  `world`, `world_meta`, `split`, and `split_sha256`, and are written to
  `results/<world>/<date>-<model>[+label].json`.
- `--save-traces <dir>` exports a raw JSON trace per run (task, outcome, score, `world_calls`, and
  read-only `atlas.db` tables `runs`, `trace_calls`, `trace_tool_calls`, `trace_texts`) before the
  throwaway profile is deleted.
- `--retries <n>` (default `1`) retries a run on transient provider/network errors; if every attempt
  fails, the run records `infra_error` cleanly instead of aborting the batch.
- A task takes a minute or two, one at a time. `--shard i/n` runs every n-th task, so n
  processes run side by side, each with its own world. `--combine <report>...` validates every shard
  matches on `model`, `with_rules`, `world`, and `atlas_commit`, then merges them:

  ```sh
  for i in 1 2 3 4; do
    PYTHONPATH=. uv run python evals/automationbench/run.py --shard $i/4 --repeats 3 \
      --max-usd 15 --label all &
  done; wait
  PYTHONPATH=. uv run python evals/automationbench/run.py --label all \
    --combine ~/code/atlas-bench/results/automationbench/*+all+shard*.json
  ```

- `--bench-repo` names another atlas-bench checkout.
- Every run is billed. `--max-usd` (default 20) stops the run once Atlas's spend reaches it, and
  `--task-usd` and `--task-calls` cap each task.

Only tasks whose apps are all ones Atlas can be pointed at are run: Gmail, Calendar, Sheets,
Drive, HubSpot, Salesforce and Slack. That is 389 of 800 tasks on `automationbench` (v1.0.6: 279
domain + 110 simple) and 121 of 230 tasks on `automationbench_v150` (v1.5.0: 11 domain + 110
simple). Adding QuickBooks and Xero would unlock 22 more domain tasks on v1.0.6.

## What it doesn't test

- Proactivity: Atlas acting on a new email by itself.
- Memory across days, and how cards look.
- The Rolodex. The profile connects to an empty fake before the world is switched on, so
  `EditCrmRecord` has no Rolodex page to change, and Salesforce edits go through `RunAppAction`
  instead.

atlas-bench's `docs/research.md` has the plan for those.
