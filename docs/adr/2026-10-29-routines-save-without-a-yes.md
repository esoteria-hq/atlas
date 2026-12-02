# Routines save without a yes

A routine is set up and changed with one tool, `routine` (actions create, get, update, pause,
resume, delete and run; `get` with no id lists them), in the user's chat, Compose, their discussion
of a card and every run of Atlas's own; `run`, which starts a run now as Routines' Run now does, is
the user's ask alone, so only their chat, Compose and card discussions may use it. It replaces `routine_propose`, `routine_manage`,
`routine_list`, `routine_schedule`, `routine_check` and `routine_change`: a routine Atlas sets up
to carry on its own work for the user (outside the user's own conversations, every routine it
creates) passes its
`goal`, must be a one-off or end (an end date, or a "Finished when:" line in its instruction), and
reuses a routine with the same goal and trigger, so stopping that goal stops it
(`atlas/api/routine_tool.py`, `routine_scheduling`).

Saving needs no yes. A clear ask saves at once, the result tells the model to sum up what the
routine does, the schedule it saved and where its results go, and the conversation shows the
Routine card (the routine as it is now, with Edit, Pause and Delete; `routine.cards`). When Atlas
only thinks a routine would help, it offers it in one sentence and saves it once the user says so;
that is the model's judgement, written in the tool's description and the writing-routines skill,
not a card. The Routines page's Save is the same: the sentence reader drafts the routine with the
writing-routines skill pasted into its instructions by code, and Save calls `routine.save`. There
is no proposal card, no typed or spoken "yes" that confirms one, and no revision of a waiting
proposal.

Code holds three rules: create and update are refused, naming the skill, unless the run loaded
`writing-routines` with `skill_view` earlier in the same task (`tasks.read_skill`, from the run's
recorded steps); every save refuses a schedule whose runs fall less than 5 minutes apart (a
one-off excepted; `routine_readiness`); and unknown arguments are refused, so no other identity or
authority can be passed in.

Users asked for "remind me every Monday at 9" and then had to say yes to a card repeating it, and
every routine came out shaped however the model wrote it that time. Reading one recipe before
every save, and saving at once, fixes both; the card after the save keeps undoing it one click
away.

This amends `docs/adr/2026-10-11-routine-executions-have-cards-on-approvals.md`, whose routines
were "configured and accepted": configuration no longer waits for an acceptance, and a run that
did the work and only has something to tell is meant for Home's Results with a line in the chat
that asked, Approvals keeping what waits on the user (per_4's approvals plan moves it there). It
amends `docs/adr/2026-10-13-atlas-schedules-routines-from-any-work.md`: in the user's
conversations Atlas schedules its own follow-ups through `routine` with a goal, not
`routine_schedule`, under the same ending and reuse rules.

Atlas's own runs (routine runs, wake-ups, rounds, Open item checks, briefs and Subagents) manage
routines with the same tool, under the same skill-read and 5-minute rules
(`.scratch/routines-rework/issues/06-runs-manage-routines.md`). A routine's run reads its routine's
id in its routine block and ends, reschedules, pauses or changes it itself with no card, carrying
on to its own result: the calling run and its Subagents are exempt from the stop and fence a
delete, pause or save applies to the routine's other runs. A one-off that ran, given a new time,
runs again then; that is how a run looks again later. The engine's own quiet retry of a passing
read failure (`routine_recovery`) stays; the model's `routine_check retry` is gone, and so is
`routine_check complete`, which is now a delete (it stops the goal's derived routines). There is
no routine proposal left: `routine.confirm`, `routine.cancel`, the stuck card's Apply and the
proposal card go.

A run someone else's message started or took in (an email, a Slack, Teams or Google Chat
message, a text, a webhook's post, none of them the user's own: the Gmail sender or the Slack
author is the user, recorded on the observation as `from_user`) has every routine create, update,
pause, resume and delete checked and then held on a `tool.action` approval card with Allow once
and Deny, click only; nothing changes until the user allows it, and allowing it makes exactly that
call. This is the interim until Auto Review judges such changes under the approvals plan
(`.scratch/approvals-auto-review/`,
`.scratch/routines-rework/issues/13-auto-review-for-outside-woken-changes.md`). Other app changes
(a calendar invite, a shared file, a Linear issue) don't count as outside messages here; Auto
Review is where that line moves. And an email routine wakes only on mail that passed sender
authentication: the receiving server's Authentication-Results (DMARC passed, or Microsoft's
composite check, or SPF or DKIM for the From address's own domain, DMARC failing overriding all);
mail failing it, or whose checks can't be read, reaches ambient work as untrusted text instead.

## Considered options

- **Keep the proposal card for every save.** Rejected: it asks the user to confirm what they just
  asked for, and a voice "yes" or typed "yes" had to be matched to the right waiting card.
- **Save without a yes, but only from chat.** Rejected: Compose and a card's discussion are the
  user's own conversations too; the same tool and rules apply there.
- **Trust the prompt to read the skill.** Rejected: a model that skips it writes the routine its
  own way, which is the problem; code refuses the save instead.
- **Keep runs proposing changes to their own routines.** Rejected: a watch couldn't end or move
  itself without the user's click, so short watches piled up and every reschedule was a card.
- **Treat every observation-woken run as outside-woken.** Rejected for now: wake-ups from a CRM or
  calendar change would put every follow-up routine on a card; messages are where outside words
  arrive, and Auto Review will judge the rest.
