# The session context is the first message

Status: accepted. Amends `docs/adr/2026-10-22-the-conversation-is-written-once.md`: the frozen
prompt is still written once per session and resent byte for byte, but what one session holds
that another of its kind doesn't now goes as the conversation's first message, not inside the
instructions.

DeepSeek, Atlas's model since 2026-10-25, caches a request by its exact prefix: the instructions,
then the tools, then the messages. Inside a run Atlas already sends each request as the last one
plus what happened since, and atlas-server-2's usage rows show it working: from 2026-10-26 to
2026-11-05, none of about 37,000 calls after a session's first read less than 80% of the call
before it from the cache. The loss was each session's first call. About 55% of them read only
6–8K tokens from the cache out of a 16–20K shared start, because the instructions held things that
differ between sessions early on: the day the session started, the user's memory, the Rolodex's
index (sorted by who was last in touch, so it changes with almost every email), the Connector
custom instructions, the task's cloud computer folder and the run's own instructions or
assignment (a routine's block, a brief's, an Open item's check, a Subagent's task). Main's
instructions are about three times the size of that release's, so each such session would re-pay
about 36,000 tokens at the uncached price, fifty times the cached one.

Grok Bot keeps its instructions the same across conversations and sends what varies as a
`<user_info>` message before the user's first message: the date, the memory facts
(`memoryFactsInUserInfo`) and a routine's instructions (`AutomationInstructionsSection`, read in
`~/code/grok-re`, builder `ce1748b`). Atlas now does the same. Each prompt builder ends the frozen
text with one `<session_context>` block holding those parts, least likely to change first
(`atlas/harness/session_context.py`), and the transport sends the text before the block as the
instructions and the block as a `developer` message ahead of the history. The instructions and
tools are then the same for every session of one kind, whatever the day, the memory or the job:
the offline probe of every kind (chat, Wake-up, routine run, brief, Open item check, Subagent,
Round, money check) shares 99–100% of the request up to the first message across a new day, a
memory edit and a different job. Before, a new day or a memory edit left 15–26% shared for most
kinds, and two jobs of one kind on the same day 24% (a routine run, a brief, an Open item check)
or 55% (a Subagent).

The stored text doesn't change shape: a session's frozen prompt holds both parts as before, so
what reads it whole (memory changed since it started, forgotten topics, rebuilds, size estimates)
keeps working, no migration is needed, and the release before still runs on it, sending the
block inside its instructions.

Pictures follow the same rule. A message's pictures went with it only on the run it came on, so
the next run sent that message as words alone and the cache stopped there: every Compose press
after one with a picture re-paid the whole conversation. A session's message pictures are now
kept in the engine's memory (`sent_pictures.py`, within 64 MB, the sessions used least recently
forgetting first) and sent with their message on every later run, as Grok Bot keeps them in its
history. They are still never stored (`2026-10-17-traces-stay-in-the-profile-and-copy-to-a-private-langfuse.md`):
a restart, the budget or deleting the session forgets them, and the message then goes with its
words alone.

## Considered Options

- Move only the date: rejected. The Rolodex's index and the run's own instructions change far
  more often than the day.
- Move the skills list and the tool catalog too, as Grok Bot lists its dynamic tools in
  `<user_info>`: not now. They change only when an app is connected or signs out, and the
  instructions keep their rank on every API.
- Send the context on the user channel, as the Task note's evidence goes: rejected. It was part
  of the instructions; a `developer` message keeps it the app's own words on OpenAI and Kimi, and
  DeepSeek reads both channels alike.
- Store message pictures so a restart keeps them: rejected. Screens and photos are never written
  anywhere, and a restart re-paying one conversation is cheap beside that.
- Warm the cache before a run, or refresh it after idle time, as Grok Bot can: rejected for
  DeepSeek, where a warming call is billed at the full price of the call it saves.

## Consequences

The model reads the day a session started, its memory and its job in the first message rather
than the instructions. On DeepSeek this changes nothing, since it reads `developer` messages as
user messages; on OpenAI they keep the developer's rank. `atlas cache` reports each session's
first run call apart from the rest, and `atlas cost` shows the session context as its own source,
so a change that breaks the shared start shows up.
