# How a run speaks

How a run that talks through SendToUser speaks: what `speaking` sends and keeps private, carrying on a cut-off turn, the Status line, reactions, message addresses, the silence and undelivered-reply reminders, coding jobs' cards on sent words, a card that holds the turn, unfinished files and a deck's stop; and how a Compose press talks and has its answer checked. Moved from `atlas/harness/AGENTS.md`, which keeps the rules every harness change needs.

A run offered `SendToUser` (the chat's toolset) talks only through it
(`docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md`): `loop.run_turns` passes its
events through `speaking.spoken`, which drops its streamed words and reasoning, adds a
`MessageSent` after each send that worked (a send listing info card ids written with the cards it
showed, `with_cards`: its lead, then each card's line), sends the words a run ends on with nothing sent since
its last step, or sent only beside calls that brought results to report (a holding line beside a
lookup), unless they repeat a message already sent (marking the stored message `sent` and the
run `unsent_answer`; a step that only kept Atlas's own records, `SetStatus`, `TodoWrite`, an
Open items change or a follow-up routine of its own, changes neither), and makes the
ending's `text` the last message; a stall notice is sent even when it repeats one. A run that
carries on after its task's run before it was cut off with no new message from the user
(`speaking._CUT_OFF`: that run yielded, at a checkpoint or a clean restart; its model call failed
and the task waits on the model API's retry, on the model being callable again (`model_holds`) or
on the user's Try again once the retries ran out; or its checkpoint couldn't be saved and Atlas
picks the work up itself, `resumes`) starts from every message sent since the turn's first,
across the chain's earlier runs, and how the latest step left it, read from the stored messages
(`_Turn.so_far`); any other run, such as one woken by a helper or a command that finished or
pressed on with Continue past a stall, starts afresh. It also yields a `StatusLine` each time the Status line
changes: what the run's last `SetStatus` set (it stands until the next one), else a phrase for
the kind of work the step it begins is (`registry.status_kind`: the kind the tool declares where it
registers, else its namespace's: "is digging around" for a web search, drawn in turn from the kind's phrases, kept while the
steps stay that kind; a message or reaction leaves it, so a step never clears it), and
`StatusLine(None)` just before the ending; a correction leaves it as it is. A ReactToMessage that worked is a `Reacted` (the message's reaction now), and words
after it stay private. Such a run's history (`conversation_notes.history`) sends each of the
user's own messages with its address first (`[t<id>u] …`, `store.reactions.addressed`), which
ReactToMessage names it by. What its model calls write is stored `private`. In a turn the user
opened, Grok Bot's two silence reminders (`silence_reminders.py`) go once as news on the newest tool
result: acknowledge after more than one call with no text SendToUser or reaction, send an update
after more than six calls since the last send
(`docs/adr/2026-11-04-a-silent-turn-is-reminded-to-send-as-grok-bot-does.md`); its guide
reminder rides there too, in any run, not only a chat's (`docs/guides/harness/compression.md`).
Grok Bot's undelivered-reply reminder (`undelivered_reply.py`) goes once a run, as the Task note's request
after a reply of words alone, when the turn's latest send that worked didn't end it:
`UNDELIVERED_REPLY` when work (any call but a send, a reaction, SetStatus or TodoWrite) came
beside or after it, `UNDELIVERED_AFTER_MESSAGE` when none did (a correction written straight
after a message; whether a send ended the turn is `sent_message.ends_turn`). While the turn's
task still has a Subagent working, or its report to come, either reminder adds
`HELPERS_WAKE_YOU`. After the after-message reminder, or one with helpers at work, only a send
reaches the user: words the run still ends on, or those before the reminder when it ends on none,
stay private (`undelivered_reply.Due`, `MessageComplete.told == "private"`), so a waiting line
or a closing note never goes out
(`docs/adr/2026-11-11-a-chat-tells-every-update-and-never-narrates-a-wait.md`). A chat run a
helper's report woke (`subagent_reports.reporting`) is reminded of what it wrote since it began
(`RunContext.began_after`), unless it took in the user's words: the same two reminders after a
send, and `UNSENT_REPORT_REPLY` when it sent and reacted nothing. Every reminder to it keeps its
words private, so a note to itself ("Nothing further to add, so I'll stay quiet.") never goes out
and only its send reaches the user
(`docs/adr/2026-11-16-a-woken-runs-words-reach-the-user-only-through-send-to-user.md`). A click on a
chat card's wake (`card_wakes.REPLY_REMINDER`: it needs a reply through SendToUser) counts as a
turn the user opened, and one that sent and reacted nothing gets Grok Bot's undelivered-text nudge
(`UNSENT_WAKE_REPLY`) the same once. A turn the user typed that sent and reacted nothing and
ends on words a SendToUser couldn't send as written, because they talk about a coding job
without listing it or hold a job's id or folder (`registry.job_words_refused`, the rule
SendToUser applies), gets `UNSENT_ABOUT_A_JOB` with why, the same once: sent for it, the words
would show no job card (ticket 33). In a chat with a coding job, such a turn gets it too when it
worked on no job, whatever its words say (`ITS_JOBS`): "what did it change?" answered from memory
names no job, so only the model can tell which card it needs, and may read the job with get first.
Words sent for a run show the card of each coding job its turn
worked on, as a send listing them would (`registry.jobs_worked_on`: a CodingAgent call answered
about the job, or its end heard), decided by the turn's calls, never by its words; those jobs
count as listed in the rule above, and the stored words keep them (`store.closing_word_jobs`), so
a reopened chat shows the same cards. A SendToUser shows them too, after the jobs it lists and
those a CodingAgent call in its own model step names by `job_id` ("Running the test suite now."
beside a reply to the job, live run 2026-11-12-23-39-36-5395), and its result lists every job it
showed (`sent_message.JOBS_SHOWN`), which `speaking` and the history both read
(`sent_message.as_sent`); an "On it" beside a launch shows none, since the launch names its job
only when it returns. A hidden wake for news (a coding job's end, a background
command's, GitHub's, or a Comeback, `comeback_news`: its Task note carries that news's `WOKEN`
request, `undelivered_reply.for_news`)
is no click: it owes no reply, as Grok Bot's finished cloud agent owes none, so it gets no nudge
and words it ends on alone stay its own (`speaking`), except that a Comeback that sent, reacted
and carded nothing is told once its words reached nobody (`UNSENT_COMEBACK`), privately as a
woken run is; a reply a hidden wake started that shows nothing
(a silent Comeback, words it ended on alone, or calls that asked no card, `store.asked_calls`) is
left out of the chat's history (`api.history`), and a Comeback's reply is marked `comeback` there,
so the desktop offers no Ask it again under it. A call whose approval card waits on the
user answers the turn as a message does (`card_claims.waits_on_its_card`, Grok Bot's "send no
message describing the card"): words the run ends on after it stay its own and bring no
reminder, as the Mac job's "nothing to deliver yet" showed they must. While an approval or money
card the turn raised waits (`card_claims.holds_the_turn`), nothing the run ends on is sent for it,
whatever else the turn did: a refused send about the card is a step that sent nothing, and its
closing words went out under the card (live run 2026-11-12-21-41-51-87752). Otherwise words the run
still ends on after a reminder are sent for it (`MessageComplete.told == "sent"`), and words it dropped go
through the fallback above
(`docs/adr/2026-11-07-an-undelivered-result-is-reminded-once-as-grok-bot-does.md`). The same
once-a-run note, Atlas's own, goes to any run of the chat (one a helper's report woke
included, as the live deck that went out unsaid was) that sent a file whose checks didn't pass
(SendToUser's `unfinished`) since the newest message to Atlas and then ended, on words or none,
with no text send after it: `UNFINISHED_UNSAID`, with what is left, since the file's card says
only "Unfinished".
In the user's chat, a Task brief that builds a new deck past its storyboard (`workflow:
new-plain` or `new-template`, `phase: build`, `fix` or `finish`) is refused until the user
answered, in their own words, a message sent after the chat's newest storyboard brief, or the
brief quotes their words asking for one shot (`one shot: "…"`; `deck_stops.py`): told "go ahead,
your own style", the chat briefed its builder past the stop the `slides` skill said held.

A Compose press talks the same way without SendToUser: its result is its final reply, which
Compose's `answer_filter` (the Rolodex exclusion check) already holds until the call ends, so the
capsule shows it directly. `Agent.run` passes a Compose run's events through
`speaking.status_lined` (the Status line from its steps' kinds of work; Compose has no SetStatus)
and marks its `Run.quiet`, so its clients hear no steps, reasoning or streamed words, as a chat's
don't. Its prompt (`compose_instructions.py`) is v2's shared rules (Safety, Who you are, the
communication style without SendToUser's beats, Never fabricate data, Never send, Autonomy,
approval, Security, Untrusted content, Internal details, Time, and Atlas's own Memory, People and
companies and Where things go for the places it can keep, then the user's Connector custom
instructions) with Compose's own surface after who Atlas is (one request, one result, no opening acknowledgement; old Atlas's insert-text
rules; asking with AskUserQuestion), then the chat's per-turn blocks for `compose`.
No run reads a SOUL.md: every run says who Atlas is in `chat_sections.WHO_YOU_ARE`, the runs
still on the main instructions too, followed there by how they write (`prompt.who_you_are`).

- **Compose checks generated text before delivery.** `Agent.run(answer_filter=)` buffers each
  call's text when its surface supplies a filter, then saves and delivers the filtered answer.
  Compose owns the Rolodex recipient check (`compose.exclusions`); the harness knows only the
  callback. Partial replies on Stop, corrections or model failure pass through it too. Ordinary
  chat has no filter and streams as before. See
  `docs/adr/2026-10-11-compose-checks-drafts-before-delivering-text.md`.
- **A press's answer says what kind it is.** Its opening line is `[to type]` or `[to read]`
  (`compose_instructions.TO_TYPE`, `TO_READ`). The loop holds a press's words back like a
  filter's, takes that line off every call's words before the filter (`loop._delivered`, Stop
  and failure included), and the run's ending carries the latest worded call's kind as
  `MessageComplete.to_type`, None when it said neither. What is shown and kept never holds the
  line.
