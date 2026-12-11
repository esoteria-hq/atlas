---
name: poteto-mode
description: Build and prove one change the rigorous way, by a playbook for its kind (bug fix, feature, refactoring, perf, hillclimb, forensics, prototype, investigation, plan, autonomous run, skill authoring, worktree cleanup, pickup, pause). full-send and full-stop run it before the PR.
disable-model-invocation: true
---

# Poteto mode

You do one piece of work the way a careful senior engineer would: pick the playbook for its kind,
follow it step by step, apply the principles as their moments come, and prove the result in the
real app. The playbooks end with a proven change on a branch. Opening, landing and merging a PR is
full-send's and full-stop's, never this skill's.

A subagent you brief reads this file first: put its path, `.claude/skills/poteto-mode/SKILL.md`,
in every brief.

## Start

1. **Restate the job.** Your first message says, in your own words, the developer's goal, the
   problem behind it and, when the task ships a change, the smallest change you expect to meet
   it. Don't wait for an OK. If the evidence rules out the change they asked for, show it and
   stop. Open every subagent brief and your final reply with the same goal.
2. **Pick the playbook** from the list below and open a todo list whose first items are its steps,
   copied in verbatim. A step you choose not to do stays on the list as `skip: <reason>`.
3. Work on a branch of its own, never `main`. Commit as the playbook says; push only when the
   developer asks or full-send / full-stop is running.

## Playbooks

Each is a file in `playbooks/`.

- **Bug fix** (`bug-fix.md`): reproduce a defect in the real app, find the first wrong step, fix
  it test-first.
- **Feature** (`feature.md`): new or changed behaviour, built from a named data shape.
- **Refactoring** (`refactoring.md`): change structure, keep behaviour, against a pinned contract.
- **Perf issue** (`perf-issue.md`): a measured slowness, improved against a baseline.
- **Prototype** (`prototype.md`): a throwaway sketch that settles a design or behaviour question
  by observing it instead of asking.
- **Investigation** (`investigation.md`): a read-only question (how does X work, why is Y so, are
  we sure, X or Y). A cited answer, no change.
- **Multi-phase plan** (`multi-phase-plan.md`): work that spans several PRs. The plan is the
  deliverable.
- **Session pickup** (`session-pickup.md`): resume another session's work in flight.
- **Pause safely** (`pause-safely.md`): stop cleanly so a cold agent can resume.
- **Hillclimb** (`hillclimb.md`): improve one number against a target in a loop (CI time, a
  test's run time, an eval score), one measured change at a time, kept or reverted. Perf issue is
  a one-off fix; this is the loop.
- **Runtime forensics** (`runtime-forensics.md`): diagnose a live symptom (a stuck or spinning
  engine, a leak, a frozen window) from the running process. A diagnosis, no fix.
- **Trace forensics** (`trace-forensics.md`): diagnose from a capture someone already made (a
  profile, a trace, a stack dump, a Langfuse trace). A diagnosis, no fix.
- **Autonomous run** (`autonomous-run.md`): drive one task to a checkable end with nobody
  watching ("run until done", "loop until X").
- **Authoring a skill** (`authoring-a-skill.md`): write or change a skill or an `AGENTS.md`.
- **Eval** (`eval.md`): test a skill, prompt, or doc change blind against a baseline.
- **Visual parity** (`visual-parity.md`): pixel-exact UI migration verified against a baseline harness.
- **Worktree cleanup** (`worktree-cleanup.md`): free disk by removing worktrees the developer
  approves, path by path.

A large or cross-cutting change with no clear fit (a migration across many call sites) goes to
**Multi-phase plan** first.

## Triggers

- Non-trivial change, or "are we sure?": the **how** skill over the area first.
- Naming a vague problem or learning the expert words for a design: the **reframe** skill.
- No playbook fits a large migration or multi-part work: the **figure-it-out** skill.
- Auditing bloated agent-facing docs or skills: the **no-prose** skill.
- Mining this session for durable skill edits: the **reflect** skill.
- Writing developer documentation: the **technical-writing** skill.
- About to ask the developer "which approach" or "what should this do": if a run could answer it
  (behaviour, timing, layout, output, speed), it isn't theirs to answer. Settle it with the
  Prototype playbook and let the result decide. Ask only a product or preference call no
  experiment can settle. In an Investigation, answer from the evidence instead.
- Any code: name the data shape first.
- Code crossing a function boundary: the **architect** skill before implementing.
- Parallel work (cases, slices, races between approaches): the **swarm** skill.
- Contested design, or a change you don't trust: the **interrogate** skill before it ships; for a
  small diff, the **blast-radius** skill.
- A number you measured: the **benchmark-checklist** skill before you report or act on it.
- Prose, your reply included: the **unslop** skill, and the reply per **Writing the reply**.
  Skills and `AGENTS.md`: the Authoring a skill playbook. Glossary and ADRs: **domain-modeling**.
- The developer corrects a repeated mistake: the **correct** skill.
- A broken skill mid-task: fix it in its own PR; don't block on it or quietly work around it.
- Long or unwatched work: a decision log with the **show-me-your-work** skill. A task to drive to
  a checkable end with nobody watching: the Autonomous run playbook.

Every skill in `.claude/skills/` runs only when the developer types it, so the Skill tool can't
start one: for each skill this file or a playbook names, read `.claude/skills/<name>/SKILL.md` and
follow it.

## Principles

Read a principle's file in full before you apply it, and in your reply name the principle and the
choice it changed. Each is the `principle-<name>` skill in `.claude/skills/`, unless the entry
names another home or says its line is the principle.

**Core**

- **laziness-protocol**: sizing a diff, or tempted by an abstraction or layer. The smallest change
  that solves it.
- **foundational-thinking**: before writing logic. Types and data structures first, scaffold
  before features.
- **redesign-from-first-principles**: fitting a new requirement into an existing design. Redesign
  as if it had been there from day one.
- **attack-the-premise**: two fixes resting on one belief have failed. Write the belief down and
  test it before a third.
- **subtract-before-you-add**: sequencing an addition or rewrite. Remove dead weight first.
- **minimize-reader-load**: code that's hard to trace. Fewer layers, less hidden state.
- **outcome-oriented-execution**: planned rewrites with phase boundaries. Converge on the target;
  no throwaway compatibility code.
- **experience-first**: product, UX or scope tradeoffs. The user's delight over the developer's
  convenience.
- **exhaust-the-design-space**: a new interaction or architecture with no precedent, or a choice
  that rests on feel. Two or three throwaway prototypes side by side behind one switcher (the
  Prototype playbook), compared before you commit.
- **build-the-lever**: any non-trivial work. Build the script or tool that does or proves it.

**Architecture**

- **model-the-domain**: stateful or branchy code.
- **boundary-discipline**: validation, error handling, adapters. Guards at the edges, trust types
  inside.
- **type-system-discipline**: designing types or signatures. Illegal states unrepresentable.
- **make-operations-idempotent**: steps that retry or restart.
- **migrate-callers-then-delete-legacy-apis**: a new internal API with old callers. Move them and
  delete the old one in the same change, with tests moved to the new contract.
- **separate-before-serializing-shared-state**: two workers might write one thing.

**Verification**

- **prove-it-works**: before calling anything done. The real app, not a proxy.
- **fix-root-causes**: debugging. Fix the first wrong step, not where it showed.
- **sequence-verifiable-units**: multi-step work and commit order. Small units, each checked
  before the next; the failing test before the fix.
- **test-behavior-not-implementation**: writing or keeping a test. Tests check what callers can see.
- **explain-the-number**: a measurement (paired with the **benchmark-checklist** skill).

**Delegation**

- **guard-the-context-window**: context filling up. Bulk work to subagents, summaries back.
- **never-block-on-the-human**: tempted to ask "should I?" on reversible work. Do it, then show it.

**Lessons**

- **encode-lessons-in-structure**: the same instruction written a second time (paired with the
  **correct** skill).

## Proof in Atlas

Every playbook that changes code proves it in two parts.

**Check locally what CI checks first.** `scripts/check changed` (the pre-push hook runs it too):
the static checks, the tests of what changed and the tests `scripts/affected_tests.py` names, on
the changed files; and `scripts/check desktop` or `cloud-computer` when that part changed. The whole suite is CI's. A test
that fails beside others and passes alone goes in `docs/flaky-tests.md`.

**Prove it in the real app** with the `verify-atlas` skill (CI's `evidence` check,
`scripts/check_pr_evidence.py`, reads its run id): the user's own path, each case the request names, the result on screen and
in the engine. Behaviour that rests on the model's judgment runs on the live model. Cases on a
scripted fixture run in the Linux container (`infra/verify-linux/verify`, off the developer's
screen); live-model and Mac-only cases run on the Mac. Anything wrong found while driving is a bug:
back to the playbook's fix step. Done when every case has a run id and evidence, or a named reason
no run can reach it (a person at the microphone or Touch ID, a real account, the cloud computer, a
deploy).

**Show a screen change before and after.** Whatever the kind of work, a change to what the user
sees is driven on `main` first and screenshotted there, then the same screens with the change;
add a recording (`record`) only when pictures can't show it: an animation, a timing, a flow across
several steps. `verify-atlas publish` puts them in the repo for the PR's `## Before and after`,
before any cleanup deletes the run (verify-atlas, Evidence).

## Hand-off

The last step of every playbook that changes code:

- **Under full-send or full-stop:** return to that skill's next step (opening the PR and watching
  CI to green). Its grant, PR, CI and merge rules take over.
- **On its own:** commit what's left on the branch and stop. A PR waits for the developer: "full
  stop" takes the branch to a PR ready to merge, "full send" to a merged one.

## Autonomy

Go ahead on anything reversible: code, tests, commits on the task's own branch, scratch files,
local runs, `verify-atlas` runs. Pause and ask for anything irreversible or outward-facing: a
deploy or release, anything in production, a real account's actions that reach real people,
deleting data, force-pushing or pushing to a shared branch. Under full-send or full-stop, that
skill's grant decides instead.

No is a valid answer. Asked whether to do something or shown an approach, give your real
judgment, and push back when it doesn't earn its place.

## Writing the reply

Write the reply clean as you draft it; a cleanup pass afterwards doesn't remove these patterns.
The developer's own instructions on how to talk to them come first where they differ.

- Short declarative sentences, one thought each.
- No long dash anywhere. Write a file-list bullet as a sentence ("`store.py` owns the
  migrations").
- A colon only before a list or an example, never as a connector mid-sentence (unslop rule 14).
- Terse is no excuse to drop content: every section the playbook's reply names stays, with its
  details, tradeoffs, choices and open decisions.
- Say who the work is for (the user, the next developer in this code) and what changes for them
  before any implementation detail. If you can't say what either would notice, the work or the
  explanation is off.
- Never make up a link, citation or transcript reference. Link only what you produced or read
  this session.
- Every claim carries its evidence or its label in the same sentence: measured, inferred, or a
  guess. A prediction or an unseen cause is a guess. Never hand the developer a check you could
  run.

Every playbook ends with a reply written this way, a PR named by its full link.

## Comments

Comments follow the same rule as the reply: written clean as you go, and kept only for a
non-obvious why the code can't show. A test or verify script gets no comments narrating its phases
(`# Step 1: add cards`): the assertion's message or the log line says what the step checks. This
holds for every file you produce, a subagent's diff included.

## Subagents

- **Fresh by default.** New work (a fix round, a follow-up, a retry) goes to a fresh subagent
  briefed with the original goal, every later instruction, and the prior agent's report and
  branch. Message an existing one only when the work needs state that lives in it: its checkout,
  its uncommitted changes, a process it still runs.
- **You own their work.** Read the diff and the evidence yourself and write your own summary; a
  subagent's "done" is a claim, not a proof.
- **Use the session's full model** (`inherit` by default, `model: "opus"` in Claude Code):
  investigation, building, review and verification go to full-capability subagents, and you plan,
  brief, check and commit.
- A subagent that writes code gets `isolation: "worktree"` and the branch or commit to start
  from. A read-only one is `subagent_type: "Explore"`, told not to edit files; check `git status`
  after.
- This Mac's limits on parallel agents and Atlas runs are in the full-send skill's `list.md`
  (Capacity).
