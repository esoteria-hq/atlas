# Does a chat load the skill a request needs?

Atlas picks a skill from one line of the prompt's skill list, `- name: description`. This eval
sends 117 everyday requests (`cases.json`), none naming a skill, to a real model with the user's
chat prompt and the tools it sends exactly as a new chat freezes them
(`prompt.build_system_prompt`, `registry.assemble_tools("chat")`). The model's `Skill` calls are
answered from the real catalog (a query by the real search, a load with the skill's
instructions), a message that doesn't end the turn ("On it.") and the Status line are answered as
sent, a read of the user's own records or the web (`scoring.READS`) as a fresh profile would, with
nothing found, asking which apps are connected with the case's own, and the case stops at its
first work step: anything else, a question, or its reply.

The first call of one of the case's own apps is let through, answered as a fresh account would
and, as the engine does, with the reminder to load the app's guide when it isn't loaded
(`guide_reminders.due`). The case then ends at that app's next call or other work.

A case passes when one of its `expected` skills was loaded by name before that step: a look at the
person first, then the skill, then the work, is how Atlas should go. `first_passed` keeps the
stricter count, the skill before any read, which every run before 2026-11-05's `fair-*` scored
(their `passed` is that count). `guided` is the count that lets the app's first call through: the
skill loaded by that app's next call, the bar for a guide; a case with no app of its own is guided
exactly when it passes. Runs before 2026-11-16 have no `guided`, ended a case on asking which apps
are connected, and counted a dropped connection to the model as a miss (a case is now run up to
three times before it is an error). Cases are grouped by where the expected skill came from (the
assistant skills, Anthropic's and the marketing skills, Atlas's own, the managed built-in skills,
Template skills, connector guides, connector skills, site guides, whose cases give the chat a cloud
computer: `cloud_computer`). The requests were written from each skill's instructions, never its
description, so a rewritten description is tested against words it was not written from: keep it
that way, and don't tune a description to a case.

Each case runs in two setups: `quiet`, with only the case's own apps connected, and `busy`, with
eight more (`BUSY_APPS`), whose connector skills and guides push the list past its budget on the
default model, so `skill_list`'s cutting decides what the model sees.

```sh
PYTHONPATH=. uv run python -m evals.skill_picking.run --label <name> \
  [--model deepseek-flash] [--model gpt-5.6-luna] [--case <id>] [--group <group>] [--setup quiet|busy]
  [--without-guide-reminder]
```

`--without-guide-reminder` leaves the reminder off an app's first call, to measure what it adds.

Each model's key must be exported (DEEPSEEK_API_KEY, OPENAI_API_KEY). A case makes at most
`MAX_CALLS` model calls; a whole run of both setups costs about $0.25 on deepseek-flash and $0.50
on gpt-5.6-luna. Results land in `results/<date>-<label>-<model>.json`, with the passes overall,
by setup and by group, and each case's steps.

The model answers differently from run to run (deepseek-flash's total moved by ten of 138 between
identical runs), so compare the mean of several runs, never one against one.

## Findings

[2026-11-05](results/2026-11-05-findings.md): cutting Template and connector skills' descriptions
first, and rewriting 144 descriptions to say when to load them, took deepseek-flash from 44% to
71% and gpt-5.6-luna from 63% to 91% (the strict count). Counted fairly (reads before the skill
allowed, `ebr-deck` and `deal-management` accepted where they fit), main picks right 78% of the time
on deepseek-flash and 96% on gpt-5.6-luna.

[2026-11-16](results/2026-11-16-findings.md): with 26 more requests and the count that lets an
app's first call through, deepseek-flash picks right 80% of the time (186.5 of 234, four runs).
The guide reminder, the sentence-aware cut and the line under a cut list hold that (191.5,
two runs) without a gain the runs' spread can show; the reminder's effect shows in the real app,
on mail and calendar tools the model calls without asking for them first.
