# Both hourly jobs read Glances, each for its own side

Glances are the one source read by both the memory upkeep and the Rolodex reading, an exception to
`2026-10-31-each-source-is-read-by-one-job.md`. Each writes only its own side: the upkeep writes
about the user into USER.md and MEMORY.md, and the reading writes about other people and companies
into the Rolodex. Neither hands a Glance's fact to the other, so no fact has two writers, which is
what the one-job rule was protecting against.

Only what the user typed in a Glance (a WhatsApp message they sent, a reply they wrote) can enter
Memory, as their own words. What they were reading, and what others wrote about them, never enters
Memory and never waits in Heard; it stays in the Glances, kept by day and searched by keyword from
a chat, the way chats are searched. A web page's claim about the user ("they're moving to
Bangalore") can therefore reach a run only when that run searches for it, never every prompt.
Anything the Rolodex reading takes from a Glance is recorded as seen, with the page or app and the
time as evidence.

Neither job has a spending limit for Glances, and Glances don't count towards the reading's daily
limit; the user will set one once real use shows what they cost. The price is the same text read
twice an hour, which on DeepSeek is small.

## Considered options

- **The reading reads Glances and hands facts about the user to the upkeep**, as it does with mail
  the user sent. Rejected: the user wanted each job to see Glances directly, and a hand-over check
  of "the user's own words" in screen text has nothing to check against, unlike a sent email.
- **What others wrote about the user waits in Heard.** Rejected: Glances would flood Heard with
  pages to Keep or Dismiss, and searching Glances when needed serves the same purpose without
  a page's words entering every prompt.
