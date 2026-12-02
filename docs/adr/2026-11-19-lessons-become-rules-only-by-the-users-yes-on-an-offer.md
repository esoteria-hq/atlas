# Lessons become rules only by the user's yes on an offer

Status: accepted (2026-11-19). Builds on
[Lessons are Atlas's own file, under the user's Preferences](2026-11-19-lessons-are-atlass-own-file-under-the-users-preferences.md)
and follows [The skill review offers skills on cards](2026-11-03-the-skill-review-offers-skills-on-cards.md).

A Lesson only holds back or quietens a kind of card. Anything more (a Preference, an Allow
automatically rule, taking out a line the user gave) happens only when the user presses yes on a
Lessons offer card (`lessons.offer`, `atlas/approvals/lesson_offers.py`). The weekly Lessons review
makes at most one, in its one model call: the answer's optional `offer` names its kind and cites
cards; code counts them (`atlas/store/lesson_offers.py`) and words the card from its counts:

- "Stop bringing these?": a "bring less" Lesson resting on six or more seen cards over two weeks or
  more, none acted on or handled elsewhere. Yes writes `Stop bringing me cards like "…".` to
  Preferences, as Stop bringing these on a card does, and takes the Lesson out as the user's word
  (`by="offer"`), so the review never adds it back on those cards and never mistakes it for a
  change of its own still to tell.
- "Send these without asking?": eight or more drafts to one person sent as Atlas wrote them, the
  newest eight seen all so. Each must be a send the Floor lets go with no card (one person, no
  attachment, file or private-file link); the rule is the sentence Allow these recipients saves,
  added through Auto Review's own rule path. Its press refuses any card naming more than one person
  or anything but an email or Slack message, and the Floor still keeps every later send on its card
  where it must.
- "Still want these?": a Preference or Standing check, word for word, whose cited cards (ten or
  more) the user saw and left or dismissed as not useful, none acted on. Yes takes the line out as
  the user's Remove does. However often those cards are left, the review writes no Lesson against
  the line: this offer is all it may do.

Dismiss changes nothing. What was offered and its answer are the card's own row in `approvals`,
read back for the rules: none while one waits, none within a week of the last, never one the user
answered or saw and left before; one that ended never seen may come again. The card carries the
Answer tag, brings no notice (it is never urgent), and ends at the end of the user's working day
as expired, never as the user's no.

Why: a Lesson is Atlas's guess and may only cost a card its ring or its place; a rule, more
autonomy or the loss of the user's own line changes what Atlas does without them, so it must be the
user's own act, as a skill is saved only at their word. Counting stays code's, as for Lessons: a
model miscounts and can cite cards that aren't there.

## Considered options

- **Reuse the "Add rule?" card for every offer, widening its lists to Preferences and Standing
  checks.** Rejected: one card kind would mean two things, an Auto Review rule said in chat and a
  change Atlas noticed, and its lists, words and wire type would carry both.
- **An Atlas card with an approval card bound to its work.** Rejected: an answer there carries the
  work on in a model run; an offer's press is code's alone.
- **A table of offers.** Rejected: the card's own row already holds what was offered and its
  answer, so a Dismiss, Bring back or expiry needs nothing kept in step.
- **Code finds the offers itself.** Rejected for now: which cards belong to a Lesson or a line of
  the user's is judgment, and one call already reads the log.
