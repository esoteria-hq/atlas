# Briefs

Brief workflows and post-meeting admission. Moved from `atlas/api/AGENTS.md`.

## Brief workflows

See `docs/specs/2026-10-12-brief-skills-and-delivery.md`: effective personal skills replace bundled
brief packages completely, with enforced source queries, and every lasting change the user asks
for in a brief is that personal version (`docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md`). Brief notes are retired: no run reads them, and
the ones kept before move once into the user's version of their brief's skill at engine start
(`brief_notes_moved.move`), its `sources` kept.
Which meetings get a pre-meeting brief or a write-up (`brief_notes.leaves_out`: every meeting, or
only those with someone outside the user's company) is checked in `brief_delivery` before an
automatic edition is admitted, so a meeting left out starts no run; asked-for editions ignore it.
The chat (`UpdateBriefNotes`) and Routines (`brief.configure`'s `pre_meetings`, `post_meetings`)
set that one switch, which `brief.settings` reads back. `brief.settings` / `brief.configure` also
carry `pre_lead`, how long before a meeting its brief comes (`config.brief_pre_lead`, config.yaml's
`brief_pre_lead`): `15_minutes`, `30_minutes`, `60_minutes`, or `day_before` (the default, what
every profile had before the choice: a first meeting with someone outside the day before, the rest
an hour before). The built-ins' `cadence` on `routine.list` is written from these settings
(`brief_cadence.built_in_cadence`). Built-in routine occurrences produce
morning, pre-meeting and transcript-ready write-ups through independent durable Tasks. A brief
names things the way the user does: its source data (the invite, the recording, earlier editions)
carries no internal id (`brief_execution._without_ids` drops every `id`, `…_id`, `…_ids`), its
instructions and the bundled skills say to cite by name and never write an id, and a body that
cites a Rolodex page or source note by its path anyway is retained with the page's name instead,
or without the citation (`store.briefs.publish`).
Completed Markdown is retained for document readers, meeting context and notification
destinations. A brief runs with the `brief` toolset (proactive's tools and `SetBriefCategory`, then
narrowed to its skill's sources): before returning, its run writes the card's Grow, Save or Answer
with a reason through `SetBriefCategory` (`tools/briefs.py`, refused whole out of shape, outside a
brief, with a headline for a meeting's brief, or naming a dollar figure nothing it read writes),
which the brief Subagent's own prompt asks for once (`background_run_text.brief_run`; neither
`brief_execution.BRIEF_INSTRUCTIONS` nor the bundled skills say it); a morning brief is also asked,
in one sentence after the brief instructions (`brief_execution.MORNING_HEADLINE`), for its
`headline` with it, one line on what today is about, kept as its title
(`store.briefs.title_by_headline`), and meeting, pre/postmeeting and morning brief cards carry no
dollar amount. Their supported
financial category is independent from their no-money presentation. A brief's first message is headed with how it came
(due on its schedule, asked for by the user, or asked for again for a rewrite) and when its source
material was gathered in the user's time zone (`brief_execution.heading`); an earlier edition cut
at 8,000 characters is marked `truncated`. Each
finished write-up is then read into parts (`atlas.api.write_up_parts.WriteUpReader`, woken by brief
delivery: one strict-JSON side call at the `rolodex` effort, recorded as task `rolodex`): summary,
decisions, risks and the meeting's promises, each decision and promise kept only when its quote is
in the transcript (the rest listed as unbacked). The transcript outranks the write-up; a
transcript longer than the 120,000 characters sent is said to be cut short. A risk is `{text,
basis: said|inferred, quote}`: `said` only when its quote is in the transcript, else it is kept
as Atlas's own reading (`inferred`, no quote). A promise is the user's (`whose: "user"`),
theirs or unclear, with its `condition` or hedge as said. The same reading returns up to two
`moments` to find in the transcript (.scratch/atlas-suggestions/spec.md), each kept only when its
quote is there. It writes no suggestions: written once, without the user and before any promise
is done, they outlived their facts (`write_up_parts.asks` holds the old ones, read by no code);
the meeting's page, once its write-up is read (the desktop's `read` on the record), asks
`page.suggest` like every other page (.scratch/personal-suggestions/spec.md, decision 5).
`page.suggest` (`atlas.api.page_suggestions`): the page's
kind, title, lines and optional `subject` (a meeting, a Rolodex page or a document, by id); code
reads the page's ground first (`atlas.api.page_grounds`: the user, with memory lines as their
words alone; their day, on a page with a subject only what touches it (`page_subjects.Touch`: its
people's meetings today, a meeting's only with all of its people, the Open items due naming them,
unread documents about them), on a list the whole day, a meeting to come saying when its brief is
written; the subject as the store holds it (`atlas.api.page_subjects`): a meeting with
whether it is to come, under way or over, its agenda, the Open items naming its people, and what
its write-up's reading found (decisions and promises, or that it found neither, when the
meeting earns no suggestion and is never sent, `page_ground.earns_nothing`); a person, or a company with its deals and people, with the promises made to or by them
in any call recorded in the last 60 days, a person Left out said so (the prompt forbids a draft to them); each with what is already prepared for it (what waits on the user for its people, each said as
its card is and where it waits: on Needs you only when Needs you shows it (`card_scope.places`, the
one rule Needs you applies), a chat's card in that chat by the chat's title, and a card review
visibility hides nowhere: a draft, with what it says (its subject and the start of its body as the card
holds them now, `page_subjects.draft_says`, at most `page_ground.DRAFT_CHARS`), an action or a
payment waiting for the user's approval, or one the user
set aside with Not now as set aside until when (`approval_attention.until`), never waiting,
a meeting's brief or write-up, a document page's document); a promise of the user's open, overdue,
done or waiting in the chat Atlas took it up in, with a draft to its person, where it waits and
what it says, someone
else's never open
but theirs and not tracked, a due said in words shown as said with its meeting's day and the days
since (overdue once 14 or more and still open), a person's or company's only those made to or by
them, and their last meeting ended, or "none on record", and one under way said as under way; what was asked there, the suggestions the user picked
lately anywhere and those ignored where the page shows them; on a list, the Rolodex pages its
lines name), rendered bounded and fenced in one place (`atlas.page_ground`, 26,000 characters at
most); then one strict-JSON
side call recorded as task `rolodex`, kept in
`page_suggestions` under a key of the page, the user's day and the ground a suggestion can rest on
(`page_ground.keyed`: the user's name, addresses and memory, the subject with a meeting's state
and what is prepared, a waiting draft's words among it, what was asked and ignored there; never their apps, skills, chats, their
day or what they picked lately, since one pick would make every page ask again), so a done
promise, a draft sent, a meeting starting or ending, or a changed memory line asks again; a failed call keeps nothing; a page whose lines hold no words, such as an empty list or
a Rolodex page with no role and nothing below its top block, gets none with no call; a
suggestion ignored where the page shows it is dropped from the answer). `suggestion.shown {place,
labels}` and `suggestion.picked {place, label, ask, how: click|voice}`
(`atlas.api.suggestion_events`, keyed) record what the user was shown and picked in
`suggestion_events` (`store.suggestion_events`), by the place (a page's subject, else a list's
kind and title, or a place of its own such as `starters`) and the user's day; a suggestion shown
there on a third different day within 14 and never picked there is ignored for 14 days from
its first show that day (`suggestion_events.IGNORED`), picks of the last 14 days are picked lately, and events go after
30 days. Stored in `write_up_parts` and `meeting_promises`
(`store.write_ups`) and carried by `meeting.get`'s `recording.write_up`. Code puts nothing on a
Rolodex page: the Rolodex's reading files the meeting's promises from the transcript. A failed reading
is kept as failed and read again a little later (1 minute, then 5, 30 and 120; after the
fifth failure, never), the page showing the write-up's Markdown meanwhile; a no-speech write-up
is kept failed with no retry. Acting on it
(`api/write_up_handlers.py`, `contracts/write_ups.py`): `write_up.tell {recording_id, index,
answer}` files one of the user's promises as a chat task of its own (its message is only the
user's: "Handle this promise from <meeting> for me: <task>." and, when Atlas needed something,
their question and answer, `write_up_handlers.asked`; what Atlas read of it from the meeting, whom,
the words, when, a condition, follows for the model alone as a block labelled Atlas's guess,
`write_up_handlers.reading`; `meeting_promises.task_id`), the same task again once Atlas has it, or
`busy` when unfinished tasks reach `execution.queued_tasks` (brief admission's limit). The
promise's `filed` (`api/promise_states.py`) is read from what its chat stored, never from a turn
ending: `done` once a card of the chat went or a step made or sent something with no card
(`tools.acts.made_or_sent`: a document made, a file published); `waiting` while a card or question
there waits for the user, or once the chat ended with nothing done; `pending` while Atlas works;
`failed` when it failed or was stopped with nothing done;
`write_up.rate {verdict up|down|null, note?}` keeps the verdict in `write_up_verdicts`, and every
later write-up's instructions carry the five newest verdicts with their notes;
`write_up.rewrite` admits a new `post` edition that `replaces` the newest (refused while one is
being written; a write-up that couldn't be written is tried again instead, the stuck edition
itself when it waits on the user), and `write_up.undo_rewrite` marks it stale (stopping it if still going) so the
earlier one is the meeting's again; a rewrite that ends without words is set aside by
`briefs.publish`. A corrected speaker name no longer starts a write-up: the user asks for the
rewrite.

Post-meeting admission stores the exact source recording on the retained brief. Speaker
corrections do not delete the retained document or automatically rewrite it.

A list page (a `page.suggest` with no `subject`: Calendar, Documents, What Atlas did, Memory,
Connectors) asks the model at most every 30 minutes (`LIST_ASKS_EVERY`): in between, a list of the
same kind and title is answered from what was last kept for it, whatever its lines have become.

The day's starters (`starters.today`, `atlas.api.day_starters`, .scratch/personal-suggestions/
spec.md decision 6): what an empty new chat offers, up to two `from_day` (`{icon, words, line}`)
and up to four `to_try` (`{icon, label, starts}`), with `written` (Atlas wrote starters for this
day and for who the user is; an empty list then means nothing earned one), `preparing` (a call
goes now) and `again_in` (the seconds until a call owed may begin, while what is kept doesn't fit
the day and the last call's interval or retry has yet to pass; none with the model off). One strict-JSON side call writes them from the user and day parts of the ground
(`user_ground`, `day_ground`, `page_ground.render`), recorded as task `rolodex`; each from-the-day
starter names the line of the day it rests on, and code drops one that names none, and one that
says Needs you about a card Needs you does not show (a chat's draft, said in its chat; the
empty Needs you says the first starter). A line of
the day (a meeting, an Open item) naming someone Left out says so, and the call is told to draft
nothing to them, as `page.suggest` is. They are kept
in `day_starters` (one row) with what they were written from: the user's day, a hash of their name,
addresses, memory and apps, and the day's facts. The read never waits on the model: it returns
what still stands (a from-the-day starter while its fact is still one of the day's; every one only
on its day and for that user) and begins a call in a one-off task (`starters`) when what is kept
doesn't fit the day as it is now. Calls are at least 10 minutes apart (`MIN_INTERVAL`) while the
day and the user stay the same, a minute after a new day or a memory or app change, one at a
time: a call claims the row (`claim`) and keeps or releases only by its own claim, so a call a
Forget overtook (the read after it claimed again) keeps nothing and frees nothing; a failed call keeps nothing and a read a minute later asks again (`RETRY_AFTER`). After a
Round ends, the pass step `RoundEnds` (own work `day_starters`) prepares them the same way.
The call is told what the user picked lately and the starters they ignored (`suggestion_events`
under place `starters`); a read drops an ignored one, and one more ignored makes the kept ones
stale without hiding them. A pick alone prepares none: it is colour the next call reads. Forget
everything clears them.
