# Money checks run again only on a real change

Status: accepted (2026-11-04).

A card's money check (the `financial` run behind its money label, `api.financial`) runs once when
the card is made, and again only when something the card is about really changed, while the card
is still followed. Each check is a whole background run whose messages, Trace and evidence are
kept, so a re-check that finds nothing new costs disk for good.

What counts as a real change:

- **The card's own words or a user's direction** (the authored-card and direction triggers), as
  before.
- **An Open item's facts** (`open_items._facts`: its words, done when, next, whose move, people,
  sources, deadline, status), so closing or reopening it counts. A check's own notes (nothing
  new, waiting for news, a failed check trying again, a pause) change only when and whether
  Atlas looks next, and re-check nothing.
- **A change in an app the check read, once it goes ahead**: the `financial_source_changed`
  trigger fires when the change is admitted to a run (`proactive_observations.task_id` set), past
  the Decision model and the Coordinator. One they let go or cancel re-checks nothing.

What is not:

- **Atlas's own look at an Open item** (amended 2026-11-25): its Next check coming due, or the
  Round's Wake-up on it. Each is admitted on the item's thread (`round_wake_ups.thread_of`), so
  the source-change trigger took it for the thread changing: every hourly "nothing new" check on
  a PR's item queued the money check of the card from that PR's thread again, stopping the one
  running (ESO-260). What such a look finds re-checks the card through the Open item's facts or
  the card's words, as any change does.
- **A memory change.** Memory's revision is a hash of the two files' text alone, so saving the
  same words again is no change, and a changed memory re-checks no card: a card's next real
  re-check reads memory as it is then. A check whose memory changed while it ran still has its
  finding refused and runs once more (`financial.check_profile`), for that card only.
- **A status card's words.** A routine's missed run, work that ended before it finished, the
  Open-items move and a login card only say how Atlas's own work went
  (`execution_cards.status_card`, the `status_cards` table): they get no money check at all.

A card stops being followed (the `financial_followed` view) once it is stopped, ignored or
blocked after six failures, once an approval card is decided, sent, dismissed, withdrawn or
expired (no longer pending), and once an Atlas card is dismissed or withdrawn. No trigger queues
its check again; bringing a card back follows it again. A blocked card is never revived. A
card's first check runs whatever happens to the card meanwhile.

Why: the server's disk filled with money checks that found nothing new. One missed-run card,
rewritten every 15 minutes, was checked 134 times; about 1,200 of a week's 1,325 checks came in
waves after a memory save re-queued every open card, many of them a byte-identical rewrite (the
old revision hashed the files' inode and modification time). Open-item notes re-queued their
card on every check-in and revived blocked cards, and a new email re-queued cards before the
Decision model or the Coordinator had let it through.

Consequences: money that arrives after an approval card was sent is recognised through the Atlas
card of the work that prepared it (its Open item's follow-through), not the sent card. Amended
2026-12-09: a standalone sent approval card (not owned by an Atlas card in `action_reviews`) whose
benefit is an open Grow or Save outcome (`closed = 0`) still re-checks on an admitted external
source change to its dependencies so realization can be recognized; once its outcome closes, or for
Answer or dismissed cards, it stops being re-checked. An edit made in the same step as Approve
isn't checked again, the card being decided by then.

## Considered options

- **Poll memory less often, or only re-check cards whose finding quoted memory.** Rejected: a
  memory line rarely changes a card's money, and the next real re-check reads it anyway; any
  wave over every open card is the cost being removed.
- **Mark a done card's row `stopped`.** Rejected: a dismissed card can be brought back, and a
  card done before its first check must still get one. A view read at each re-check follows the
  card's current state instead.
- **A column on `execution_cards` for status cards.** Rejected: the release before reads that
  table's rows by position, so an added column would break a rollback. A table of its own
  (`status_cards`) expands only.
- **Mark status cards ineligible, as brief cards are.** Rejected: an ineligible card is still
  checked (only its amount is left out), which is the cost being removed.
