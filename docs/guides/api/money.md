# Money

The month at a glance (`worth.tally`), canonical financial values (`financial.summary`) and
Finance's money picture (`finance.picture`). Moved from `atlas/api/AGENTS.md`.

- Finance's money picture (`finance_picture.py`, `registry_finance.py`): `finance.picture {}`
  runs each connected money app's catalogue reads at once (Stripe's balance and open invoices,
  QuickBooks' unpaid invoices and this month's profit and loss, Xero's unpaid invoices; the app
  table `READS`) and answers `{cash, owed_to_you, overdue, spent_this_month, read_at, failed,
  cut}`. Unpaid invoices are read page after page (Stripe after the last id, QuickBooks from a
  start position, Xero by page), up to 1,000 an app; an app with more is named in `cut`, its owed
  and overdue holding only its newest 1,000.
  Each figure is `{amounts, apps}`: one amount per currency (`{currency, amount_minor, apps}`,
  its `apps` those whose answers hold that currency), summed across apps and never across
  currencies, and the apps that answered for it, so `apps` with no `amounts` means none (nothing
  overdue). Owed and overdue are the books' alone while QuickBooks or Xero is connected, so a
  Stripe invoice synced into them counts once; Stripe's open invoices count only with no books
  connected (`Read.ceded_to`), and never stand in for books that didn't answer. Cash and spend
  keep their apps. Overdue is past its due moment (Stripe) or due day (the books), in the user's
  time zone; spent is the profit and loss's cost of sales, expenses and other expenses from the
  month's first day to today. An app with any read failing, or answering in a shape the picture
  can't read, leaves all its figures out and is named in `failed`. Nothing is kept, and only the
  user's ask reads it: Finance calls it when it opens and on the user's refresh, never on a
  timer, and no job of the engine's imports it (`tests/api/test_finance_picture.py`;
  `docs/adr/2026-11-18-the-round-never-reads-money-apps.md`). Other money apps have no reads in
  it yet.

- The month at a glance (`month_worth.py`, `registry_worth.py`): `worth.tally {month?}` (the
  user's month as "2026-10", in their time zone, UTC until a computer says theirs; the one under
  way when null) answers `{month, figures, answers}` from `store.month_worth`: `figures` is one
  `MonthFigure {book, amount_cents, currency, basis, how}` per book and currency, dollars first
  and Grow before Save, over the cards that went out in the month, each deal once at its latest
  amount; `answers` the cards that went in it with no Grow or Save figure (a chat reply is none). A routine's
  `RoutineView.worth` and `routine.list`'s `worth` now project unresolved finite canonical
  financial benefits, each benefit once. Home and Trail financial totals use `financial.summary`;
  the legacy tally's answer counter remains independent from monetary category and realization.
  `tool.action` uses an opaque executor supplied by the API; stored arguments are immutable.
  Every `ApprovalCard` carries its `yes_word`, named by its kind (`kind_views.yes_word`, from `yes_words`: Send, Book,
  Update, Cancel meeting or Decline, Accept/Decline/Maybe, Add to note, Spend credits, Launch,
  Buy, a money app's own word from `finance_catalogue.YES`, Run for a raw request; a calendar
  card's from `store/calendar_yes_words`, which the chat wake after the user's decision,
  `harness/card_wakes`, names too: "pressed Decline on", "said "Accept" to") or, on a
  tool.action card, by the tool's declared card (`action_views.action_view`, which also draws its
  `tool_action` lines from the exact stored call; a raw Google or Microsoft request in a task
  shows its `request` instead). `compose.app_act` takes the lit card's `yes_word`: said alone or
  with "it", it approves as "approve" does. A message to people (email, Slack, iMessage) also
  carries `yes_key`, the words on its key naming who it reaches by first name, as the Rolodex
  knows them (`kind_views.yes_key`: "Send to Sam", "Send to Sam and 2 others", "Send to #deals"),
  never counting the user (the account it sends from, or any address they connected); it is
  computed again on every read, so a card coming back with the user's edits names the edited
  people; a Ramp purchase's names what it pays ("Buy $399.00"; a Link purchase, allowed in
  Link, has none); it is never spoken or read, and null elsewhere, where the key says the yes word.
  Once a card goes, its `link` opens what it did in its own app and `link_app` names that app
  (`approvals/result_links.py`, kept as the card's `result_link`): a Gmail message's thread by
  its id, an Outlook message's `webLink`, a calendar event's `htmlLink`/`webLink` read back after
  the change (none for a cancel), a HubSpot, Salesforce or Pipedrive record at its account, the
  item a tool's write answered with (`html_url`, `url`, `webUrl`… at its top or on its one item),
  and Slack's permalink. Reading a link back never fails the card.
  Pending tasks wait on `approval`, cannot bypass it with Continue, and resume from outcomes.
  Work paused with its routine (`routine-pause`, or a run of a paused automated routine) is the
  user's choice: its execution card never needs them, and `task.continue` refuses it with "Resume
  the routine first." (`tests/api/test_paused_event_work.py`).
  Unknown effects remain on reconciliation and accept only a verified user receipt via task.resolve, except a website send Atlas finds on its own page first (`site_sends.look_for_sent`) and a checked send (`checked_sends`: an email or new meeting it finds by its card stamp, a Slack message it finds by its words, a calendar update, cancel or answer it reads back), also settling one proven not sent as failed, each recorded as Atlas's check; while Atlas checks on one (`checked_tries.checking`, the card's `checking`) it is published at once saying so, its task is not put on reconciliation and its Atlas card is not stuck, so a card ended unknown, broken part way or left unknown by a restart is asked about only once Atlas can't tell; checked sends a restart left unknown are looked for at start (`ApprovalDesk.carry_on`). After a restart, a step takes the outcome its bound card recorded (`action_reviews`), and one that only read a page is read again rather than asked about. A money research run's cut-off `SubmitFinancialFindings` hears from its findings row whether they were recorded (`financial.submitted`); a second submit is refused anyway, the first having ended the research.
  Durable task inspection, Stop, continuation, answers, reconciliation and sharing use typed
  `task.*` contracts. `task.list` reads every task, a session's, the session's newest top-level
  task with its subagents (`latest`; subagents run in sessions of their own), the session's
  hand-overs (`hand_overs`: every Subagent of any of its turns that asked the user to Take over,
  oldest first, whatever its status), or one task with its subagents (`task_id`). Each Subagent
  carries `started_by`, the call of a run in its chat that started it (or the Subagent it works
  under), so its cards sit under the reply holding that call. `session.marks` answers in one query which sessions' newest top-level
  task is unfinished: `needs_you` while it waits on the user's answer, sign-in, allowance, Continue past
  its step limit or reconciliation, else `working`. `routine.*`, `event.ingest`, `cost.read` and notification delivery contracts
  expose engine-owned schedules, bounded spending and notifications of cards that need the user. See the task runtime guide.

## Canonical financial values

`financial.summary {month?}` returns simultaneous `in_play` and `realized` figures, separate by
currency, with canonical benefit breakdowns, sources, supported quantities and recognition
history. `in_play`, each breakdown's `remaining_cents` and each card's `FinancialView`
`remaining_cents` all read one count (`financial_accounting.in_play`), so the waiting line the
desktop sums from cards and the money line agree: each benefit once, and an Atlas card's own
benefit only when its work prepared no approval card carrying finite money, and no card the user
dismissed (or Atlas withdrew or replaced, or a failed one the user was done with)
(`2026-10-25-a-draft-and-the-work-that-prepared-it-count-once.md`). `FinancialView` on authored action/execution cards supplies one eligible conditional
amount and authoritative category; unknown is null. `financial.changed` is sent after commit to
all clients. Reconnect, focus and month rollover reread summaries. Financial runs are internal
research tasks; ordinary task lists omit them. A run reads its card and the card's context as
`financial_evidence.readable` text (indented JSON, every JSON text inside decoded), the same text
`SubmitFinancialFindings` checks a quote against, so a passage copied from it matches as written
(`.scratch/verification-2026-11-03/issues/66-financial-helper-reads-the-card-plainly.md`).
The existing durable Agent recovers their work;
read-only financial steps can be safely repeated after interruption. Authored revisions,
connection/Stop checks, observation cursors and benefit revision snapshots reject stale results.
Meetings carry no stake, and pre/post/morning brief amounts are null. `worth.tally` remains a legacy
compatibility interface, while routine figures and the new breakdown read canonical benefits.

`financial.summary {month?, area?}` with a work area answers only that area's money: the
benefits whose cards are in it, by a card's own area or else its chat's (`financial.outcomes_in`), their breakdowns, what of them is
in play, and the month's realization of them alone. A benefit behind cards of two areas counts in
the first in `WorkArea`'s order, so the areas never count one benefit twice; one behind cards of
no area counts in none. Without `area` the answer is the whole profile's, as before.
For assessed cards, `approval.value` corrects additional conditional benefit, with user provenance;
it never recognizes money. Unassessed legacy cards keep the older Worth behavior.
