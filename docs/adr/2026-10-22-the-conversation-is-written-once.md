# The conversation is written once

Status: accepted. Amends `docs/adr/2026-10-15-the-task-note-goes-after-the-history.md` and
`docs/adr/2026-10-17-task-evidence-is-separated-from-developer-authority.md`: the Task note keeps
its two parts, labelled evidence on the user channel and the trusted developer part, but is no
longer rebuilt after the history on every call.

A `user` message after the history starts a new turn for gpt-6-luna: it drops its reasoning from
before that message, and OpenAI caches the request only up to the first reasoning item. With the
evidence part rebuilt there on every call, every run on the live server read 13–31% of its input
from the cache, the same ~13K tokens on every call of a run (a live Sales & Outreach run on
2026-10-21: 13,019 of up to 132K). The live probe (`scripts/probe_gpt6_luna.py --task-note` and
`--note-accuracy`, 2026-10-22) read 31–33% of calls 2–3 from the cache with that note, 97–98%
with nothing rebuilt after the history, and the model reasoned less; a task whose answer needed
news arriving mid-run was answered right 3 of 3 times in every shape.

So, as Hermes does (`agent/turn_context.py` `build_api_messages`: per-turn context once, the
same bytes on every pass; `agent/turn_iteration_prep.py`: mid-run notices appended once, "cache
safe"), what the model needs is written into the conversation once, when it happens, and never
rewritten or re-sent. The Task note is stored after the message it follows (`message_notes`) and
sent right after it on every later call: when a run starts or resumes, after the user's words a
run takes in, after a compaction (newer than the summary and the kept tail's notes), and with a
request Atlas makes (a Check-in, a Subagent's limit, the To-do reminder, the Subagents' report,
the answer before a card). A private checkpoint's request goes after the history unstored, as
its reply is. While the run works, what the model hasn't heard (cards the user decided,
Subagents that finished or wait) is written once as engine-owned `atlas_news` on the newest tool
result, from the outboxes the user's next message or a resumed run would also empty
(`approvals.reported_at`, `tasks.parent_told`): evidence, never the app's voice. Each request is
the previous one plus what happened since.

## Considered Options

- Keep rebuilding the note after the history, its evidence as a `developer` message: rejected.
  It caches (97–99% in the probe) but gives quoted source text the app's voice, which the
  2026-10-17 decision exists to prevent.
- Keep rebuilding it with `reasoning.context: "all_turns"`: rejected; the probe read 31–33% from
  the cache with it.
- Send the evidence as a synthetic tool result: rejected; the probe read 31–33%.
- Compare each call's note with the last and send the differences: rejected. Each change is
  written where it happens instead, so nothing depends on finding it by comparison.

## Consequences

Memory or skills another session changes while a run works reach the model at the next run. The
time is the note's time; a long run reads later times from the messages after it. A compaction
mid-turn ends with a note on the user channel, so the model starts that turn's reasoning again,
once. `CheckSubagent` (first named `subagent_status`) names why a Subagent waits.
