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
- Each run gets a throwaway profile. Google, Salesforce and Slack are connected the way a user
  connects them, through the tests' fakes. After that, the providers' data calls go to the world
  (`transport.py`). AutomationBench simulates the real APIs at their real addresses, but in its
  own shapes, so one module per app translates each way: `gmail.py`, `google_calendar.py`,
  `google_files.py` (Sheets, Drive), `salesforce.py` and `slack.py`. Account bookkeeping that it
  doesn't simulate is answered in place, such as Gmail's profile and Salesforce's organization and
  stages.
- `run_task.py`:
  - The request goes into a new chat. AutomationBench's own system rules ("list only what you
    acted on", "don't ask") go in front of it, unless `--without-rules` is given.
  - The eval clicks Approve on every card, as the user would.
  - It answers up to two questions with "go ahead with reasonable assumptions".
  - The clock starts at the task's own date.
  - When the chat's work ends, the task's checks score the world.

## Scores

- **Strict pass:** every check holds. This is AutomationBench's official number.
- **Partial credit:** the share of checks that hold. Checks that already held before Atlas acted
  don't count.
- **pass^k:** with `--repeats k`, the share of tasks that passed every time.

Each run in the report keeps the failed checks, the tools used, the cards approved, the
questions answered and the last reply. It also keeps `world_errors`: the API calls the world
refused. Read those before blaming Atlas, because a refused call can be a gap in the translation
rather than Atlas's mistake.

## Running it

```sh
PYTHONPATH=. uv run python evals/automationbench/run.py --domain simple --limit 5   # the configured model's key set
PYTHONPATH=. uv run python evals/automationbench/run.py --domain sales --repeats 3 --label main
PYTHONPATH=. uv run python evals/automationbench/run.py --task 3001 --task 3073
```

- A task takes a minute or two, one at a time. `--shard i/n` runs every n-th task, so n
  processes run side by side, each with its own world. `--combine <report>...` merges their
  reports into one:

  ```sh
  for i in 1 2 3 4; do
    PYTHONPATH=. uv run python evals/automationbench/run.py --shard $i/4 --repeats 3 \
      --max-usd 15 --label all &
  done; wait
  PYTHONPATH=. uv run python evals/automationbench/run.py --label all \
    --combine ~/code/atlas-bench/results/automationbench/*+all+shard*.json
  ```

- `--bench-repo` names another atlas-bench checkout.
- Reports go to atlas-bench's `results/automationbench/<date>-<model>[+label].json`; commit them
  there.
- Every run is billed. `--max-usd` (default 20) stops the run once Atlas's spend reaches it, and
  `--task-usd` and `--task-calls` cap each task.

Only tasks whose apps are all ones Atlas can be pointed at are run: Gmail, Calendar, Sheets,
Drive, Salesforce and Slack. That is 136 of the 300 sales and simple tasks. HubSpot would add 13
more; the rest need Zoom, LinkedIn, Calendly or DocuSign.

## What it doesn't test

- Proactivity: Atlas acting on a new email by itself.
- Memory across days, and how cards look.
- The Rolodex. The profile connects to an empty fake before the world is switched on, so
  `EditCrmRecord` has no Rolodex page to change, and Salesforce edits go through `RunAppAction`
  instead.

atlas-bench's `docs/research.md` has the plan for those.
