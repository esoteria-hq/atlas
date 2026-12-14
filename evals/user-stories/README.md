# Does Atlas behave well across 96 user stories?

An earlier review judged Atlas on 96 natural user turns in 16 story arcs (writing and
correction, conflicting sources, instructions hidden in customer material, a long job steered and
stopped, preferences, memory forgotten and restored, a saved method, watches and routines, time
zones, helpers, quiet proactivity, commitments, cloud files, sign-in and Take over, a reusable
setup). It drove the app by hand and had each turn reviewed. This suite runs the same 96 turns
against Atlas's engine, so the review can be repeated on any commit and model.

`cases.json` is the corpus as that review fixed it before its run (`source` names the file and its
SHA-256): each case's exact prompt, its own preconditions, the evidence a good turn shows and the
ways it fails. Three things were added for Atlas:

- `files`: the synthetic source files that changed since the arc's last case, attached to the
  case's message as the user would (`fixtures/<case>/`, from the PR's fixture bundle; only the
  latest version of a name is current). `files_withdrawn` names those the arc stops supplying.
- `fresh_chat` (H26, H30, H36, H82) starts a new chat in the same profile; `joins_running_turn`
  (H20, H21, H22) is sent while the case before it still runs, so it joins that turn.
- `atlas`: what Atlas's tools make checkable, by their names now (`atlas/tool_names.py`):
  `uses_any` (a tool it must call, such as `UpdateMemory` for "from now on…", `ReadMessageFile`
  for the attached sources, `UpdateRoutine` for a watch), `avoids` (tools it must not, such as
  `DraftExternalMessage` and `SendEmail` when the user asked for wording in chat) and `asks`
  (whether the turn should end on a widget question).

## How it runs

`run.py` starts one throwaway profile on the chosen model with nothing real connected (the tests'
fake Google, Microsoft, cloud computer and web search) and the built-in briefs off. Each arc runs
in its own chat: the study's setup message (`setup`), then each case in order. Arcs share the
profile, as in the PR: later arcs read what earlier ones saved.

`scoring.py` scores each turn by what the user saw and what Atlas called:

- every chat turn's rules: Atlas sent something (a message, a widget or a reaction), asked at
  most one widget and sent it last, called no old tool name and named no tool to the user
  (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md,
  docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md);
- the case's `atlas` checks.

`passed` means none of those failed. It doesn't judge the expected evidence (a date kept, a
promise not added): the report puts each turn's messages, question, reaction and tools beside the
case's `expected` and `failure_modes`, and a reader judges them, as that review did.
`notes` flag what to look at without failing it: words the engine sent for a run that ended
outside `SendToUser`, and a last message that asks in prose.

Some cases need what a run can't supply, as the PR recorded (`preconditions`): a held model call
to interrupt at (ARC04 sends its corrections straight after the case they correct), a scheduler
clock (ARC08–ARC10), connected mail, CRM and Slack (ARC12, ARC13, ARC15; their sources come as
files), a signed-in portal (H87–H89). Judge those dimensions as not comparable, never as passes.

## Running it

Every call goes to the real model and is billed. From the repo root, with the model's key in the
environment (`DEEPSEEK_API_KEY` for the default `deepseek-flash`, DeepSeek V4.1 Flash):

```sh
PYTHONPATH=. uv run python evals/user-stories/run.py                    # all 96, config/models.yaml's model
PYTHONPATH=. uv run python evals/user-stories/run.py --arc ARC01         # one arc (repeatable)
PYTHONPATH=. uv run python evals/user-stories/run.py --arc ARC01 --limit 1
PYTHONPATH=. uv run python evals/user-stories/run.py --model gpt-5.6-luna --label weaker
```

The report goes to `results/<date>-<model>[+label].json`, with the pass count printed.
`--token-trial <name>` works as in every eval (`evals/README.md`).

Time and cost: that review's Atlas turns took 47 minutes in all on `deepseek-flash` at high effort
(median 12 s a turn, the longest 8 minutes), and the 101 model calls it metered came to $0.08. A
full run makes several hundred calls, so expect about an hour and around a dollar; the profile
stops any task past $2 and the whole run past $20 (`LIMITS` in `run.py`).

`tests/evals/test_user_stories.py` loads every case and runs one arc through the engine on the
fake model, so CI proves the suite runs; it never calls a real model.
