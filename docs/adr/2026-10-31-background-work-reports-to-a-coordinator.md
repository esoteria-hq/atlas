# Background work reports to a Coordinator

Status: accepted (2026-10-31). Financial delivery timing amended by
[The money label runs only on shown cards](2026-11-01-the-money-label-runs-only-on-shown-cards.md).
Wake-ups amended by [Wake-ups read the chat's prompt](2026-11-04-wake-ups-read-the-chats-prompt.md):
they stay runs of their own, not Subagents, and their cards don't pass through the Coordinator.
App changes amended by [Jev's wake starts a Wake-up directly](2026-11-05-jevs-wake-starts-a-wake-up-directly.md):
no notice wakes the Coordinator; the Decision model's wake starts the Wake-up.
Rounds amended by [The round starts Wake-ups](2026-11-05-the-round-starts-wake-ups.md): an Open
item that needs work now gets a Wake-up the round starts, not its check; a check set for a later
date still reports here.

Amended 2026-11-04: Wake-ups and rounds are not Subagents
(`.scratch/verification-2026-11-03/issues/70-no-user-runs-and-adr-drift.md`, D15). As built, the
Subagents are the four typed kinds: routineRun, openItemCheck, brief (the automatic briefs, and
since this amendment a brief the user asks for with Run it now) and financial. A round is the
Coordinator's own run.

A notice no routine owns goes to the Coordinator. LookIntoNotice then starts a Wake-up: a root run
on the main instructions, as before the Coordinator existed. Its card reaches the user without a
second decision, because the Coordinator has already decided the change was worth looking into.
The Wake-up may delegate to Subagents of its own. The Coordinator's own decision in Open items is
an existing item's Next check, nothing else. This was chosen when notices were built
(`.scratch/background-coordinator/issues/11-notices-wake-the-coordinator.md`, Comments), and it is
Grok Bot's way: an ambient change wakes its main bot, not a helper. Reporting a Wake-up's card
back to the Coordinator was rejected, because the same change would be decided twice.

Atlas's background work runs as Subagents that report to one agent per user, the Coordinator, as
Grok Bot runs its routines as helpers that report to the main bot (PR #166). The four background
kinds of work (routines, rounds, Wake-ups and Open item checks) run as Subagents, with four new
Subagent types beside the chat's: routineRun, openItemCheck, brief and financial. Every report
opens with done, quiet, stuck or failed. Done wakes the Coordinator, which decides whether the
Subagent's drafted card becomes a card (and may edit it); every card it makes then goes to the
financial Subagent automatically after it shows on Approvals. Stuck wakes it too: it fixes
what it can, and otherwise a routine the user set up pauses and shows as stuck on Routines, with the
reason and one fix or a question the user answers there (the answer is written into the
instruction and the routine runs once), while Atlas's own work becomes a card on Approvals only
when the fix is worth asking for, and is otherwise let go. Quiet wakes nothing; failed is retried
by code and wakes the Coordinator only when it repeats. A notice wakes the Coordinator, and the
round is its hourly job, handing each Open item's check to a Subagent.

One failed run skips this: the run a pull request's close starts in a routine babysitting that
pull request is its last, so no later run retries it, and Try again on Routines would start a run
without the close. Its card is stuck on Needs you with Try again at once, and the routine ends
once that card is no longer stuck (ESO-550, `github_events.ended_by`).

The Coordinator starts afresh each time it is woken (its report batch, Open items, memory, the
routine's history), takes the oldest 20 reports waiting (and 20 notices, each with what the change said
when it arrived, never only its ids) in one run, leaving the rest for the next, and runs one at a time; none starts within five minutes of a run that failed.
A run counts as going while it is ready, running or in a wait that ends by itself (its helpers, a
command, a busy provider, a retry, the model held for everyone), so it keeps what it took; one
waiting on the user, who never sees it, has ended, and what it held waits for the next. Its
instructions are a Subagent's, built as PR #166's helper types are, plus one short section; it
never gets the chat's main prompt. It cannot ask the user, send anything or change memory; it may
pause a routine or write the user's answer into its instruction. A routine's run may change, pause
or delete its own routine, as Grok Bot's may; any other routine goes through the Coordinator.
The user never sees the Coordinator by name.

Why: the background kinds were separate root runs, each with the long main prompt, each deciding
its own card and its own stuck card, so a routine that needed the user could only guess or raise a
stuck card among the approvals. One deciding agent with short Subagents is what Grok Bot does, lets
a fix be tried before the user is asked, and gives the Routines page a stuck state of its own.

This supersedes [A routine reports in the chat it was asked in](2026-10-25-a-routine-reports-in-the-chat-it-was-asked-in.md):
a chat confirms a routine it set up, in its own words, and nothing about the routine's runs comes
back to it. It amends [Atlas does rounds, not routines](2026-10-19-atlas-does-rounds-not-routines.md)
(the round is the Coordinator's hourly job), [A failing routine tells the user once](2026-10-29-a-failing-routine-tells-the-user-once.md)
(a routine's stuck state leaves Approvals for Routines; a connection's one Reconnect card stays) and
[Financial evaluation starts from prepared cards](2026-10-17-financial-evaluation-starts-from-prepared-cards.md)
(the evaluator runs as the financial Subagent). It keeps
[Only the user's own runs change memory](2026-10-25-only-the-users-own-runs-change-memory.md), and
takes the line "Routine runs, rounds, wake-ups and Open item checks running as Subagents" out of
the Out of Scope of `.scratch/grokbot-subagents/spec.md`.

## Considered options

- **Code chains the steps (Subagent, then financial, then the card) with no deciding agent.**
  Rejected by the developer: one agent should see each report and decide, as Grok Bot's main bot
  does.
- **Every ending wakes the Coordinator.** Rejected: most runs are quiet, and each wake is a model
  call; Grok Bot's quiet runs don't wake its main bot either.
- **The Coordinator as one long conversation, as Grok Bot's main bot is.** Rejected: it grows with
  every wake and costs more each day; a fresh run reads what it needs from Atlas's stores.
- **Stuck work of every kind on Routines.** Rejected: Open item checks, Wake-ups and rounds are
  Atlas's own, and the user would find stuck items there they never set up.
- **Keep a routine's chat line for its findings.** Rejected by the developer: a chat is one way to
  ask for a routine, not where its results live.
