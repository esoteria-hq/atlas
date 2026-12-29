# What Atlas did

The Trail: the calls Auto Review let go, `trail.list` and its records, seen rows, dismissed cards and bringing one back. Moved from `atlas/api/AGENTS.md`.

- What Atlas did lists each call Auto Review checked as it ran that then ran
  (`store.trail_reviewed`, records `reviewed:<id>`): a run's typing and clicking on a website or
  in an app on the cloud computer as one line ("Acted on crm.test on the cloud computer"), a
  routine or skill saved, a routine resumed or run now, and every other checked call in its own
  words ("Clicked in an app on your Mac", "Ran a command on your computer", "Used your password
  manager"), each `by` what let it go. A line in an app on the user's own computer names it as
  it is read (`files_computer.apps_word`: "your PC" for a Windows app's user). A Subagent's start or new direction is no longer checked,
  so it leaves no line; one kept before still reads "Started on “…”" or "Gave new direction on
  “…”". Atlas's commands, deletes and pages it only opened on its cloud computer are its
  own working, never a line (live 2026-11-07 they were 16 "Ran commands" lines and counted as
  acting in the user's name). None of these receipts is a Result on Home, and each resolves its
  link and say-so through its root task's session (`trail.root_sessions`). A card the user's typed "send it" decided (`decided_by` `typed`, `typed_yes.py`,
  `ApprovalDesk.typed_yes`) is `by` `typed`.

- What Atlas did reads through `trail_handlers.py`: `trail.list {before?,
  kind?, words?, limit, unseen_results?}` merges the store's records (`store.trail`, `store.trail_cards`, `store.trail_rolodex`) with the
  memory log's adds and replaces, live briefs first and then newest first, and pages them behind an
  opaque `at|id` cursor. A read words this month's cards and the last seven days', and only
  places older cards, the runs and the memory lines (each one's time, id and kind, `trail.Placed`)
  until a page shows them (`trail_kept.worded`); a search words them all. Home sets `unseen_results` to filter unseen work that ran without a card
  before pagination, so unrelated Trail activity never displaces its results; `counts` are the whole Trail's and `today` is in the user's time zone;
  `month` counts the whole Trail's records that went `out` in the user's month (the one
  `worth.tally` counts), by `by`, whatever the page or narrowing: What Atlas did's month line says
  it, so it never counts only the rows read so far.
  Reading starts no money research: `trail.shown {ids}` is Home saying which Result rows it drew
  (the first six, the rest once "N more today" opens), and only then does a card Result's research
  start, once (`financial.results_shown`; ids of anything else change nothing); `trail.list`
  carries its `financial` view once it finishes; a Result with no card record (`coding-pr:<id>`) has
  none.
  Records: each card that was sent, failed or may have gone (`card:<id>`; dismissed ones did
  nothing and aren't listed), with `sent` from the payload as approved, `out` unless it stayed on
  the user's own notes or guest-less calendar, `by` own for an edit Atlas's own work made without a card
  (`trail.atlas_tasks`), else the routine whose run drafted it, else asked (direct work the user
  requested) or the user's yes, `value` its `card_worth` once it went (none carries no figure), and
  `opens` where a card that went shows in its app (its https link and `link_app`, as the card
  reads, for the receipt's Open in …; none for a card kept in a shape that no longer reads); a card
  that went with no figure is an answer (`answer`, the same `month_worth.ANSWERED` rule
  `worth.tally` counts, so the Answers door holds what the month line counts); one that went and
  changed only what the user keeps with Atlas (a Rolodex delete or forget, a skill saved) is
  `done_for_you`, with `changed` the other pages it rewrote by name, and opens its receipt. A chat reply is no
  record (the user, 2026-11-06). A card from a page's ask box opens
  that page, not its hidden chat (`trail.links`; one from a Rolodex page opens nothing until the
  app shows the pages); one from a chat opens the chat. Each ended run of the user's
  routines (`run:<task>`; the brief routines' runs are their briefs); each result Atlas's own work
  finished with (`result:<task>`, `by` own, round or tidy_up, its link `card` to that Atlas card, so a result that
  faded off Home at the end of its day is still here; `origin` `atlas:<origin_kind>`, `atlas:check` for an
  Open item's check, `atlas:round` for a Wake-up the hourly round started, read from its
  observation since its card keeps `origin_kind` "event", its `by` kind `round` with the round's
  reason as name, which the desktop words "Started by the hourly round: <reason>";
  `atlas:tidy_up`, `by` kind `tidy_up`, for one the hourly tidy-up started to redo a card out of
  date, "Started by the hourly tidy-up: <what changed>"); briefs (`doc:<id>`, live
  while written) and finished published files (`file:<id>`: a helper's only once handed over, and
  where a task sent the user any of its files with SendToUser (`sent_files`,
  `published_files.mark_sent`), only those, else the newest of each name, so working copies never
  show; a deck's storyboard never, sent or not, as it is a step of the work); the Rolodex's readings as one inbox run per
  the user's day and outcome (`inbox:<day>:ok|failed`, `by` own: "Read what's new into your
  Rolodex", a reading still at work not yet); the people's pages Atlas's own changes updated (not
  the user's word), "Updated Priya Shah's page" for the day's newest three and one row for the
  rest (`rolodex:<day>:<path>|more`, `origin` `rolodex`, the rest's row `covers` how many), each
  person by name, never a raw address (`trail_rolodex.shown_name`: a page Atlas named by an address
  takes the name a message gave it, else the address's part before the @, which alone names an
  address the user forgot; the Left out record a forget keeps is the user's change, so no row);
  and the memory log
  (`memory:<id>`, `origin` `memory`, each line's origin as What Atlas knows reads it, `memory_origin.py`, and
  no Undo's put-back line; an unreadable log is named in `unreadable`).
  `trail.read {ids}` marks rows seen (`store.trail_seen`); a row older than a week counts as seen.
  `trail.dismissed` lists the cards the user dismissed (`DismissedCard {card: atlas|approval, id,
  heading, dismissed_at, withdrawn_reason}`, `store.card_dismissals`; an approval card a result's
  Dismiss took along isn't listed, it comes back with the result; `withdrawn_reason` is Atlas's
  reason for an Atlas card it withdrew itself, `item_cards.withdraw`, which `ExecutionCard` carries
  too) and `trail.bring_back {card, id}` brings one back
  (`card_attention.py`, `execution_attention.bring_back`): an Atlas card to Home with the
  approval cards its Dismiss took, a withdrawn card that said something with its words; a card
  whose work was stopped and said nothing (an expired question or draft, a stuck or asking card's
  Dismiss) would show nothing, so its Open item's check runs now with why
  (`next_checks.run_now`: its Next check set to now, the reason in the check's first message) and Atlas asks again on a fresh card if it still needs the user, the answer
  saying so (`brought: "check"`, else `"card"`) so the desktop tells the user; the dismissal
  goes once, its opportunity decline with it, and the draft cards it took stay listed (refused
  when the item is closed, paused, stopped or has no check); refused too when the card's Open
  item has another card now, an approval card's by its Atlas card's item
  (`execution_attention.approval_may_come_back`); an
  approval card to waiting (`approvals.bring_back`: refused when its work was stopped or changed,
  or for a website card, whose page was let go, and a Link purchase, which Link cancelled).

- `trail.undo {id}` (keyed per press) is a record's Undo, the user's alone: the model has no tool
  for it. Only a skill the skill review saved itself has one (`undo: offered` on its record,
  `trail_cards._undo`; `docs/guides/api/skill-review.md`). `skill_suggestions.undo` takes a new
  skill away or puts back the SKILL.md an update replaced (`replaced` in its payload), only while
  the skill is still the version Atlas saved (`saved_version`); otherwise nothing changes and the
  answer says so (`{undone: false, said}`). Once it takes, the row's outcome keeps `undone_at`
  (`approvals.mark_undone`) and the record reads `undo: undone`; a second Undo answers
  `{undone: true, said: "That was undone already."}` and changes nothing, and one cut off after
  the files went back finishes on the next press. A record with no Undo is refused.
