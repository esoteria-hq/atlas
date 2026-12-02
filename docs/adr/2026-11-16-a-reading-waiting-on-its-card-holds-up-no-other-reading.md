# A reading waiting on its card holds up no other reading

Status: accepted (2026-11-16).

A Rolodex reading's write that deletes a person, company or group page waits on the floor's card
("Allow Atlas to delete 1 Rolodex page?"), which the user decides on Needs you. While it waits the
reading no longer counts as at work (`rolodex_readings.at_work`): the next reading due starts by
the ordinary rules. The waiting reading keeps its people (`rolodex_to_read.given_to`), so no other
reading is handed them, and its batch settles once the user's decision lets it end. A reading
waiting on a question is treated the same way. A stuck wait never stands for a reading: it ends
(`2026-11-16-a-run-nobody-can-continue-ends-instead-of-waiting.md`).

Why: in the audit of 2026-11-16 (`.scratch/rolodex-audit-2026-11-16/issues/01-readings-stop-for-good-when-one-waits.md`)
a reading waiting on that card counted as at work, so until the user decided no reading of any
kind started, however long that took.

## Considered options

- **The reading's delete leaves a Rolodex note instead of a card.** Rejected: the documents keep
  the card. A destructive delete, a Rolodex page among them, keeps its card or refusal whoever
  asked (AGENTS.md, the floor; `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`,
  amended 2026-11-07), and a note is handed to the next reading, which would meet the same floor.
  Only a Round's work brings no card, and a reading is not a Round.
- **Hold every reading until the user decides.** Rejected: the user may not look at Needs you for
  days, and every reading would stop with it.

The cost: once the user decides, the waiting reading may carry on beside another reading. Each page write is checked against the version it read (`rolodex_pages.write`), so one
reading never writes over another's change unseen.
