# Forget everything takes Atlas's Wake-ups, and rebuilds every frozen prompt left

Forget everything deleted the user's sessions and the Rolodex readings' sessions, but not the
sessions of Atlas's Wake-ups. The user never sees those, yet they held what an outside email said
about the user and other people, the heard line and the Rolodex note the run saved from it, and a
copy of USER.md and MEMORY.md in their frozen prompt. A brief's or a routine run's session also
kept its frozen copy of the memory and the Rolodex's index.

Forget everything now deletes every Wake-up's session (a root task woken by a change, toolset
`wake_up` or `connection_assessment`; `wake_ups.sessions`) the way the user's Delete does: a
Wake-up at work stops, and its cards and its Atlas card go with it. Routine memory is forgotten
before the sessions, since a Wake-up's staged progress row names its card and would hold its task.
Then every session left has its frozen prompt built again from the now empty memory and Rolodex,
as a change of the main instructions rebuilds it (`frozen_prompt.rebuild_every`), so a routine's
instructions and pinned tools stay as they were.

The surprising part is the cards. Forget everything used to say it keeps cards. A Wake-up's
waiting card (a draft reply to the email that woke it) is that email's content and Atlas's take on
it, so it goes with the session, as a card in the user's own chat already did. Cards of other
work stay: a routine run's, a brief's, a notice about a stuck connection or a missed run.

## Considered options

- **Keep a Wake-up's session while it has a waiting card.** Rejected: the card and its session
  hold the very words Forget everything promises are gone.
- **Empty a Wake-up's messages and steps but keep its rows.** Rejected: a task, its steps, notes,
  sources and Notepad each hold text, and resuming a task with no history is worse than ending it.
- **Drop the frozen prompts instead of rebuilding them.** Rejected: a session with no prompt is
  built as new on its next run, from that run's instructions alone, and a waiting routine run
  would lose its routine's.

## Rounds, first discovery and routine runs (issue 17)

The same holds for the other runs Atlas starts itself, each taken as far as nothing kept needs it:

- **A round's session goes**, as a Wake-up's does: a round brings no card. Its row in `rounds`
  stays without its note, so no slot that ran is replayed and the next round opens with no note.
- **First discovery's sessions go, with their cards**, like a Wake-up's: a card it brought is an
  email's content. It doesn't run again: its coverage, batches and each finding's identity stay,
  so it neither reads the 30 days again nor brings the same finding twice, and a batch at work
  when Forget everything ran is read again. A finding's quote goes, and one whose card went counts
  as seen, so Home doesn't say it found something that isn't there. Running it again was
  rejected: it would bring back the same cards from mail the user already saw, and its findings'
  limit and dedupe would be lost.
- **A routine run keeps its session and task, but a finished run's messages and steps go** (its
  Subagents' with them). Its card, what it told the user's chat, its files and the routine's
  history are the user's and need the task, while a finished run's transcript is read again only
  as background (a search of past work, a card's worth research). A run at work or waiting on
  the user (a card waiting for a yes, a stuck card's Try again) keeps its history, since
  continuing it needs it, until a later Forget everything finds it finished; emptying it would
  break the card the spec keeps. A brief's run keeps its own, as the brief is kept.

Rebuilding every frozen prompt took 35 s for 1,000 routine runs, nearly all of it looking over
the skill folders for each prompt; one look serves them all now (`skills.catalog.one_look`), and
it takes 3.7 s.

## A card's worth research, and the changes that started routine runs (issue 18)

Each card's worth research was handed what the card's run read last and USER.md and MEMORY.md,
read sources of its own, and quoted them in what it found. Forget everything takes those words
and keeps the money, since the user was promised the figures already on their cards stay right:

- **The research's session goes**, at work or not, as a round's does: it brings no card. Research
  at work lets go of its card, which is researched again from what is left. This runs last, so
  research that starts again while it runs reads only what Forget everything left.
- **Kept source material stays without its words.** A `financial_evidence` row keeps its refs
  (provider, account, resource: where it came from), which name a figure's source in "How?", and
  loses its content. Proof that a portion of money was earned is checked only against the current
  research's own evidence, so nothing checks the emptied rows again.
- **A finding keeps everything but the passages it quoted.** Each quote in the card's, the
  benefit's and every revision's assessment, the research a user's own figure replaced and each
  recorded portion becomes `FORGOTTEN_QUOTE`; its source, the figures, Grow, Save or Answer, the
  goal, the reasoning and the arithmetic stay. "How?" then names each source without its words,
  and a portion's history its stage and money alone. The ledger's amounts, dates and proof keys
  (hashes of what was cited) are untouched, so the month's totals stay the same, and researching
  a card again matches its benefit and portions as before and counts none of them twice.
- **A finished routine run loses the change that started it and each that joined it** (an
  event's own data, up to 12,000 characters); why it started stays in Atlas's words, and a joined
  change's row stays without its words, so the same change never joins twice. A run yet to begin
  keeps its own, to begin with.

Rejected: deleting the findings, the ledger or the benefits, which would change the money the
user sees and have the research count again what was already recorded; keeping the quotes, the
very words the user asked Atlas to forget. The goal and reasoning are Atlas's own words about a
card that stays, like the card's own text, so they stay with it.
