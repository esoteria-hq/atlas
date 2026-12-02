# Lessons are Atlas's own file, under the user's Preferences

Status: accepted (2026-11-19).

What Atlas learns from what the user does with the cards it brings unasked goes in one file of its
own, LESSONS.md, never in memory, a skill or a prompt. The user's settings, Preferences and
Standing checks outrank every line of it, and Atlas weighs a line against the case in front of it.
Once a week the Lessons review (`atlas/api/lessons_review.py`, the `lessons.review` job) reads the
Cards log of the last 28 days, LESSONS.md, the user's Preferences and Standing checks and the lines
the user removed, and makes one model call that answers with line edits. Code counts and the model
judges: code keeps an edit only when every card it cites is in the log, computes each line's record
from those cards itself, and refuses a line whose cards are too few (a "bring less" line needs
four seen cards from three threads on three days, none acted on or handled elsewhere; a "keep
bringing" line three acted on from two threads; a "how to bring it" line, which can quieten a
kind as a "bring less" line can, the same four seen cards from three threads on three days, none
handled elsewhere, though cards acted on may count). The model
decides what a pattern is and how wide a lesson may be. A line with no fresh evidence for 35 days
lapses.

Why: only the user's own words enter memory (`docs/adr/2026-10-30-who-may-change-memory.md`), so
what Atlas infers can't sit beside what they said; a file of its own can be shown, corrected and
undone line by line, and ranked below their word. Only a card the user saw teaches: a card that
expired while they were away says nothing about what they want, and counting it would read a week
off as "bring less". The memory upkeep reads what the user said, every hour; the review reads what
they did, and a pattern of what someone does shows over a week, not an hour, so it is its own
weekly job and not part of the upkeep (`docs/adr/2026-10-31-each-source-is-read-by-one-job.md`).
Counting is code's because a model miscounts and can cite a card that isn't there; judging is the
model's because real lessons ("CI failure mail from GitHub", "recruiter mail") don't fit a fixed
list of kinds code could match.

## Considered options

- **Lessons as Preferences lines.** Rejected: the user's word would be mixed with Atlas's guesses,
  and a Preference outranks everything else Atlas weighs.
- **A table of lessons matched by sender and kind.** Rejected: real lessons don't fit a fixed
  ladder, and a model reading a page handles the edge cases a matcher can't.
- **A learning agent that writes Jev's prompt, memory and skills, as the architecture document's
  section 7 first had it.** Rejected: memory and skills change only at the user's word, and a
  lesson may only hold back or quieten a kind of card, never change what wakes Atlas.
- **Counting every card, seen or not.** Rejected: an unseen card is no signal.
