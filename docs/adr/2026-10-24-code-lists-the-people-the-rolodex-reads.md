# Code lists the people the Rolodex reads; the model reads and judges them

Narrowed by `2026-10-25-a-forgotten-person-stays-forgotten.md`: the list leaves out the people the
user said to forget.

Narrowed by `2026-11-11-a-person-is-read-once-the-reading-gives-them-a-page-or-heading.md`: a
person is ticked off by their page or heading alone, and someone only ever on mail a third party
sent is not listed.

The Rolodex's first fill and nightly reading no longer choose what to read in the user's mail and
calendar, nor say when they are done. Code reads the envelopes of the user's mail back three
years and every meeting on their calendar (who, when, subject, thread; never a body), leaving
out spam, promotions, list and machine mail and robot addresses as the providers mark them, and
lists everyone on them. A reading is handed a batch of people, the last in touch first, each with
every thread and meeting they are on, and reads each thread in full before it gives the person a
page or a `not kept` heading. Code ticks a person off only when every thread handed for them was
read in that reading and the page or heading is there, tries them again otherwise, three times at
most, and says a source's first fill is done once its envelopes are read back and no one waits.
The night's reading is handed whoever has something new that day, once the envelopes were looked
at, with the day's chats and routine runs listed by session. Each person's page ends with a
`## Touches` section code keeps from the envelopes; a page the model writes keeps it as code wrote
it. Headings are added to log.md one at a time by code (`rolodex_log`), never by rewriting it.

This narrows `2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`, where the model chose
what to read and code kept only guardrails. On 2026-10-24 the first fill of both live profiles
read about fifty searches of 25 messages over three years and logged Gmail done: about 255 of the
277 people one user wrote to or met had no page (129 of 163 for the other). Nothing checked what
was read or the claim that it was done. The pages stay the model's: who belongs and what a page
says are its judgment, from the content.

## Considered options

- **Keep the model choosing, with a stronger instruction.** Rejected: the claim of done would still
  go unchecked, and the skim was within what the instruction allowed.
- **Batches by time (all of 2024, then 2023).** Rejected: a person would be pieced together across
  many readings and is easy to miss; by person, the whole history is read at once.
- **The model writes the touches.** Rejected: the dates and senders are facts code holds, a page is
  rewritten whole on every change, so the list would be retyped each time, and code can't miss or
  invent one.
