# A run's kind is a row its task names

Status: accepted (2026-11-06); built by `.scratch/run-kinds/`.

What kind of run a task is (the user's chat, Compose, a routine's run, an Open item's check, a
brief's run, a Wake-up, a Connection assessment, first discovery, Atlas's own work, a Round, the
tidy-up, the Coordinator, a Rolodex reading, financial research, a discussion, a brief's
discussion, a login card's sign-in, or a Subagent of one type) is one row of one table:
`RunKind` in `atlas/store/run_kind.py`, `KINDS`. A row names the toolset its tasks store and the
properties every reader asks of it:

- sealed;
- the user's own conversation, or their chat itself;
- never asks;
- drives the screen;
- talks through SendToUser;
- brings cards;
- a Round;
- a Subagent's or a background run's, and of which type.

`kind_of(toolset, subagent_type, subagent=)` resolves the row from what a task stores.
`Run.kind` and `Run.root_kind` carry it with the run a decision reads. The offered toolsets, the
registry's `kind_tools` and `subagent_tools`, the prompt (`build_system_prompt(kind=)`),
dispatch's sealed refusal, the loop's delegation nudge, the Round's no-card rule and delegation
all read it.

Before this, nothing said what kind a run was. The prompt worked it out from tool names:

- `PublishFirstDiscovery` meant first discovery;
- `UpdateRoutineProgress`, without AskUserQuestion or SetBriefCategory, meant a saved routine's
  run;
- AskUserQuestion chose between a Wake-up's and a Connection assessment's catalog;
- SendToUser meant the user's chat.

The loop looked for the chat's opening line in the prompt. The sealed set, the own-conversation
rule and the toolsets that never ask or drive the screen were sets of toolset names. The
own-conversation rule was written three times. A guess went wrong at least once: a sign-in's
catalog was named a Connection assessment's, so it was told to look up 15 tools it already sends.

## Decisions

- **The row lives in the store, beside `Run`.** It holds no tool names, so it needs no
  tools-layer import, and every layer may import the store, so no new import contract is needed.
  The tool lists stay in `tools/toolsets.py` and `tools/discovery.py`, keyed by the row's
  toolset. A row that held its tools would have to live in the tools layer, and then the store's
  `Run` couldn't carry its kind.
- **The kind is resolved, not stored.** A task's stored toolset and type already name its row.
  A kind column would need a migration and would be a second truth that could disagree with
  them. Resolving it this way:
  - A toolset alone names its untyped row, else its one typed row: task recovery resumes a run
    with its toolset alone, so `kind_of("financial")` is still sealed.
  - A toolset no row names is an unknown kind with none of the properties.
- **The surface stays an input to the prompt.** It picks the main instructions' surface section
  and the tidy-up's role, and a stored session keeps its surface. The kind says which prompt a
  run reads where the surface doesn't.
- **A sentence gated on its tool stays gated on the tool.** A section or sentence that names a
  tool comes only with it. That rule is about the tool, not the kind, and a narrowed run that
  lacks the tool must not be told of it.
- **The loop's `speaks` stays the tools it was given.** A test pins each kind's
  `talks_through_send_to_user` to SendToUser being in its catalog.

## Considered options

- **Store the kind on the task.** Rejected: it needs a migration, and the stored toolset already
  names it.
- **Put the whole row, tool tuples included, in the tools layer.** Rejected: the store's `Run`,
  which every decision step reads, couldn't name its kind.

## Consequences

- A new kind of run is a row plus its toolset's tools. Every reader picks up its properties
  without a new set or check.
- Only the user's own conversation is offered UpdateSkill. The offered toolsets leave it out of
  every other kind, which is now the one place the rule is written.
- The rows recorded by `docs/adr/2026-10-29-routine-runs-get-chats-tools.md`,
  `docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md`,
  `docs/adr/2026-10-30-subagents-come-in-grok-bots-types.md`,
  `docs/adr/2026-11-03-background-runs-read-the-chats-prompt.md` and
  `docs/adr/2026-11-04-wake-ups-read-the-chats-prompt.md` are unchanged.
- The main instructions carried a routine and a Round surface section that no real run read, and
  44 of `tests/harness/test_prompt.py`'s tests checked them (`.scratch/run-kinds/issues/08`).
  They were deleted on 2026-11-06 with the other words no real run reads, and the tests build
  from real kinds (`.scratch/unused-prompt-sections/spec.md`).
