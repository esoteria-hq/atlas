# The Atlas balance (Stackless) and Sales quotes

`balance.read`, the Sales quote card, the user's business address, and retained campaigns and their CRM activity. Moved from `atlas/api/AGENTS.md`.

Retained campaigns have canonical campaign.get/list contracts and attach their current plan/progress to Task views. task.stop also fences linked campaigns and records the exact owned provider pause, with failed/unknown controls visible as blockers. Brief sales source access is only the bounded retained SearchCampaignOutcomes read; a briefing does not authorize new effects.

Campaign CRM activity recording uses selected native HubSpot/Salesforce/Pipedrive accounts, exact observed contact identities and durable per-account receipts. Actual sends/replies and missing people are reconciled independently of outreach; pending CRM updates appear in the existing Task panel. Current requested scope, ownership and Stop fences apply. See `docs/adr/2026-10-14-campaign-activity-keeps-the-selected-crm-current.md`.

`balance.read` (`atlas_balance_handlers.py`, `contracts/atlas_balance.py`) serves the user's Atlas
balance for Settings → Account: `available_micro_usd`, `held_micro_usd` and every entry (kind,
amount, time, Sales quote), newest written first, from `atlas.store.atlas_balance`. A charge's
provider and reference stay in the ledger, off the wire: the app never names Atlas's suppliers.

A Sales quote is the `sales.quote` card (`ApprovalCard.quote`, `contracts/approval_quotes.py`
`SalesQuote`, built by `quote_views.quote_of`): `who`, each line (`step`, a `QuoteStep`:
`companies`, `people`, `work_emails`, `phones`, `mailboxes`, `domains` or `research_and_writing`,
the last free, its price and most 0; `what` in the user's words, `most`, `per` (an Atlas mailbox's
price each is a `month`'s, a domain's a `year`'s, its most cost for every month or year paid;
null otherwise), `price_each_micro_usd`, `most_cost_micro_usd`), `mailboxes` (`QuoteMailboxes`:
how many Atlas mailboxes and for how many months; null when it buys none), `mailboxes_ready`
(`QuoteMailboxesReady`: once they are bought, how many are ready to send, of how many, from
`store.atlas_mailboxes.readiness`; null before then or when it buys none),
`sending` and `footer` (for a campaign Atlas runs: `QuoteSending`, the user's connected `mailbox`
it sends from, or `atlas_mailboxes`, how many Atlas mailboxes send it, the other null, `owned`
when those are the user's own from an earlier quote rather than ones this quote buys, `emails` each
person gets and `over_days`; and the lines every email ends with, the user's company and postal
address then the reply-stop line; both null for a quote that sends nothing), `renewing` (for a
renewal quote, `QuoteRenewing`: when the Atlas mailboxes it renews end and `until` when the months
chosen keep them; null otherwise), `maximum_micro_usd` ("up to"),
`set_aside_micro_usd`, `balance_micro_usd` and `left_after_micro_usd` (while it waits, the balance
read now, once per `cards_viewed`, which every caller gives the engine's clock's `now`; once
decided, the balance it was proposed with), `held_back` (why Pay can't be pressed now, also
refused on `approval.decide`, `sales_quotes.held_back`: gone stale, a day after it was priced or
once a price it was priced with is no longer in effect; Atlas's lookups paused (Blitz's allowance
used up, for an hour); more than the balance it was quoted with; the balance gone down since and
no longer covering it; or more records than the Profile's Blitz share has left this month once
paid quotes keep theirs, or that share used up), `expires_at` and,
once settled, `receipt` (each line that looks something up: quoted, found, not found (none for a
search) and charged; the total charged, returned and the balance after; `stopped` when the work
stopped before it finished, the user's Stop or the task failing; `paused`, in plain words, when a
pause on Atlas's lookups stopped them, else null; `mailboxes_end_at`, when the Atlas mailboxes it
bought end, else null; a mailbox line's found is how many it bought). Its `summary` is said
from the payload as it stands, so a revision's is its own. It is click-only and takes no edits
(`edited` always false: its months and Change in words are Atlas pricing it again);
Change in words revises its plan (above), `approval.revise` first checking the price of a new
number of Atlas mailboxes (`approvals.mailbox_quotes.for_revision`). `approval.quote_months
{approval_id, months}` (`atlas_mailbox_handlers.py`, `contracts/atlas_mailboxes.py`) keeps a
waiting quote's Atlas mailboxes for `months`, the card's 1, 3 and 12 buttons
(`mailbox_quotes.with_months`, priced again at the price checked, in place:
`store.approvals.change_waiting`; a renewal quote's `mailbox_renewals.with_months`, at the prices
it was made with), answering the card still waiting, then approval.update; a card buying none, or
months that aren't a whole number, 1 or more (`mailbox_quotes.paid_months`: no most, the Atlas
balance bounds them, holding Pay back), is refused (`INVALID_PARAMS`). A renewal quote's Change in words changes only
its months, priced afresh (`mailbox_renewals.revised`); `approval.revise` checks no price for it.
The engine's own jobs (`engine_jobs.py`) include one for each placed Atlas mailbox order
(`atlas_mailboxes.renewal:<order>`, a `proactive.jobs.RowJobKind`, `approvals.mailbox_ends`): a
week before its mailboxes end it posts the renewal quote in the chat that bought them (that chat
deleted: the newest chat a renewal of theirs is in, else a chat it starts, titled "Your Atlas
mailboxes", with a finished task of its own, `store.tasks.posted`, for the notification), as a
reply of Atlas's own (`DisplayMetadata.posted`, which `history.history_messages` shows as a reply
of its own: its words, the step `ProposeMailboxRenewal` and the card) with its approval
notification (`store.notifications.card_posted`), once no run is going there, publishing it as
`approval.request`;
at the end unrenewed it withdraws a waiting renewal (`approval.update`), pauses the campaigns
sending from them, says why in each chat it concerns (a posted reply, no notification, once
that chat is free) and has the supplier end them. `atlas_mailbox.list` serves
the user's Atlas mailboxes for Settings → Account (`AtlasMailbox`: address, domain, order, months,
`ends_at`, state), the soonest to end first. `task_recovery`'s loop
looks for each Atlas mailbox order whose answer was lost among the supplier's orders
(`approvals.mailbox_orders.look_again`), looks at each placed one's mailboxes while any is getting
ready (`approvals.mailbox_readiness.look`) and publishes the card as `approval.update` as more of
them are ready, and once every one is (the tasks waiting for them, wait reason `mailboxes`, carry on; a new message in
their chat continues one too, `task_admission`, and the execution card doesn't count it as the
user's turn), and settles each paid quote whose task ended, or whose
campaign launched (its first email went), and has no lookup still asking nor mailbox order unknown
(`approvals.sales_quotes.settle_ended`; one whose card went with its deleted chat settles
keeping no receipt) and publishes the card as `approval.update` with its receipt, and publishes each waiting quote whenever why its Pay is held back changes
(`sales_quotes.waiting_held_back`: it went stale, Atlas's lookups paused (Blitz's 402) or started
again, the Profile's Blitz share or the balance ran short, or it can be paid again; one first seen
held back, as the engine starts, once), so the card holds Pay back, with its reason, as it
happens. The same pass publishes every waiting card (a quote or any other) whose `review_problem`
changed (`task_recovery._reviews`: its task stopped, its source corrected; a later chat message
alone changes nothing, docs/adr/2026-11-11-a-new-message-keeps-a-waiting-card.md), so no card
looks decidable that the engine would refuse. `create_app(blitz=)` takes the lookups' client
(`blitz_from_config()` otherwise: the server's `BLITZ_API_KEY`), passed to every run's tools.

`rep.business_address` and `rep.save_business_address {company, address}` (`rep_handlers.py`, <!-- allow-word: rep -->
`contracts/rep.py` `RepBusinessAddress`, `BusinessAddress`) read and save the user's business <!-- allow-word: rep -->
address for Settings → Account (`atlas.business_address`, config.yaml's `business_address:`):
null until saved, here or by `SaveBusinessAddress` when Atlas asks in chat; saving collapses
spaces and joins the address's lines with commas, refusing either empty, a company over 120
characters or an address over 300 (`INVALID_PARAMS`). Every email of a campaign Atlas runs ends
with it.
