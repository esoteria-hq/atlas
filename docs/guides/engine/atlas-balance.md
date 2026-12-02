# Atlas balance (Stackless)

The user's Atlas balance, Sales quotes and everything they buy (Atlas's own lookups, Atlas mailboxes and their renewals), unknown lookup outcomes and Blitz coverage. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

`atlas.store.atlas_balance` is the user's Atlas balance: one per-Profile ledger
(`atlas_balance_entries`, `202610151900_atlas_balance.sql`, which also seeds every Profile's
$1,000.00 testing grant once) of dated grant, hold, charge and release entries in integer
millionths of a dollar. `hold(quote_id, maximum)` sets a Sales quote's maximum aside, rounded up to
the cent, atomically (`BalanceShort` when not covered; one hold per quote), keeping the exact
maximum (`maximum_micro_usd`, `202610152200_…`); `charge(quote_id, amount, provider=,
reference=)` records one provider call's exact cost inside that open hold, its charges never
passing the exact maximum (`NotCovered` past it, without a hold, or once settled; a hold from
before keeps its whole amount as the limit); `settle(quote_id)` rounds the quote's
charges once to the nearest cent, half up, and writes the release of the rest; `read()` gives
available (grants − charges − open holds, always whole cents), held, and the entries newest
written first; `open_holds()` the quotes paid and not yet settled. Every write is one `BEGIN
IMMEDIATE` transaction, so two connections at once (two quotes paid together, charges racing
settlement) each see the other's writes whole (`tests/store/test_atlas_balance.py`). Atlas's own
cost records (`call_allowances`, `research_charges`) never move it.

A Sales quote is a `sales.quote` card (`atlas.approvals.sales_quotes`): no user connection
(`connection_id` NULL, account "Atlas"), click-only, nothing editable. Its steps are `STEPS`, in
the card's order: `companies` and `people` (searches: a line counts what they found),
`work_emails` and `phones` (per-person lookups: a line counts each person looked up), each a
`blitz_result` a find, and `research_and_writing`, free (no unit: priced at nothing, never
charged, left off the receipt; a plan of free steps only is refused). Its payload is the plan
priced by `priced(who, plan, prices, available=, now=)`: `who`, `lines` (each `step`, `most`,
`price_each` and `supplier_cost_each` in millionths, `priced_on` (None when free), `most_cost`), `maximum`,
`set_aside` (the maximum up to the cent), `balance` when proposed, `price_list` (the newest price's
date) and `expires_at` (a day on). Approve refuses while Pay is held back (`unpayable`, by
`held_back(payload, paying_now(database, now))`, in plain words): the quote has gone stale
(`stale`: `expires_at` passed, or a line's unit now has a price in effect other than the one it was
priced with: a newer entry, or one changed or gone), the maximum is more than the balance it was
quoted with, or the balance has gone down since and no longer covers it. Change in words
(`approvals.revising`) rewrites only `plan_of(payload)`, who it's for and each step's most (0
leaves a step out), and `requoted` prices that plan afresh into a new revision (`expires_at` a day
from then; 1 to `prospects.max_per_list` each, refused otherwise); on a quote gone stale the same
plan renews it at today's prices. `waiting_held_back` gives each waiting one with why Pay is held back now, which the
API's recovery look publishes whenever it changes (gone stale, lookups paused or started again,
the share or the balance short, payable again). Executing it is `pay`: the hold and the card `sent` in one write (failed, nothing
held, when the balance moved), so `action_reviews.settle` readies the task and `task_recovery`
carries it on at once, the accepted quote in its Task note. `approvals.execute` first awaits
`replied(card)` while the proposing task is still running (Pay pressed while Atlas is still
replying): the run then ends waiting on the `sending` card, and paying carries it on, so the work
Pay started runs before the quote can settle. A lookup for that task family, its Subagents'
included, needs `covering(task, step)` (an accepted quote with an open hold and room on that
line: `most` less what a search found, or less the people a lookup asked about, and less what
lookups still asking claimed), then claims room for each call before asking with `ask(quote,
wanted)` (an `Asking`, up to `wanted` of the line's room as it stands, in one write; None when
none is left or the quote settled), so lookups at once never pass the line together, and ends
it with `charge(asking, found=, records=, provider=, reference=)`, `found` a lookup's one or
none or a search page's results: the supplier's records at the line's price inside the maximum,
and the tally (`store.sales_quotes`, `sales_quote_lookups`, `outcome` asking, answered or
uncharged, `202610152201_…`); a `NotCovered` charge, or `uncharged(asking)` for an answer lost
or refused, leaves it uncharged (never charged; Esoteria absorbs a lost one), its room back on the
line. The receipt is found of quoted for each line that looks something up, a search's misses
none, and `stopped` when the work stopped before it finished. Every recovery look `settle_ended`
settles each paid quote whose root task completed, failed or stopped (`stopped` for those two),
or whose card never became sent, once none of its lookups is still asking, and keeps the receipt
as the card's outcome (`store.approvals.keep_outcome`), which the API publishes. A quote's
records are the balance's, not its chat's: deleting the chat (`session.delete`, `task.delete`
of its last task, Forget everything) first settles its paid quotes as Stop does
(`sales_quotes.settle_chat`), one with a lookup asking or a mailbox order unknown settling at a
later look with no card (`settle_ended`), and keeps its lookups (so the Blitz share still counts
them), pauses, Atlas mailbox orders (with the quote's `lines` they are charged within), mailboxes,
renewals and notices (`202610161200_…`, which rebuilt them without the cascade from the card or
the chat). At start
(`approvals.settle_interrupted`) the lookups the last process was still asking end uncharged.
Esoteria's one Blitz key serves every Profile, each keeping to its Blitz share
(`config.blitz_share`, `approvals.blitz_share`): every Blitz call waits its turn within the share's
requests a second (`Blitz.sent`, one per process, `blitz.rate_limit`); the records used this
calendar month (UTC) are summed from what each answered lookup recorded, every quote's
(`store.sales_quotes.records_since`), a lookup claims no more than the share has left and stops
once it is used; and Pay is held back, after stale and before the balance's reasons, while
Atlas's lookups are paused, and after them when the quote's `records_most` (each Blitz line's
most) is more than the share less this month's records and what the paid, unsettled quotes may
still use (`PayingNow.share_left`). Blitz busy (429) is waited on as it asks, uncharged; its
allowance used up (402) pauses Atlas's lookups for an hour (`store.atlas_lookup_pauses`,
`202610152300_…`, a row per quote it stopped), so the receipt carries `paused` in plain words. Blitz (`atlas.integrations.blitz`:
`companies`, `hiring`, `people`, `employees` a page at a time, `work_email`, `phone`,
`lookups_configured`; what the searches ask and answer is `integrations.blitz_search`) is the
supplier behind it, on the server's key, never named to the user: a 422 on a search is a
`BlitzError` naming the fields it refused, a prospect list it fills has source `blitz`, which
tools show the model as `atlas`, made by `make_list` as Apollo's are, so campaign preparation
reads it the same.
A quote for a campaign Atlas runs from the user's own email carries `sending` (`sending(mailbox,
connection_id, emails, over_days)`: one of the user's connected Gmail or Outlook mailboxes, the
emails each person gets, 1 to `EMAILS_MOST` (a campaign plan's longest sequence, older than
Stackless), over any whole number of days from 0, whatever the user said or Atlas chose) and
`footer`, made by `atlas.business_address.footer` from the user's business address (config.yaml's
`business_address:`, `business_address()` / `save_business_address`):
"{company} · {address}" then `STOP_LINE`. `priced` refuses a campaign without the address
(`NEEDS_ADDRESS`), which `ProposeSalesQuote` turns into asking the user once. `plan_of` adds `emails`
and `over_days`, so Change in words changes the sequence, never the mailbox. Which campaign a
quote funds is `atlas.store.stackless_campaigns`: the first planned in the task family of an
accepted quote with `sending` once it is paid, and no other (`UpdateCampaign` takes the family's
`unspent(task)` quote, unsettled and funding none yet, and binds the campaign to it with `fund`,
`stackless_campaign_quotes`, `202610161400_…`; `funding(campaign)` reads that binding, so a
second campaign planned in the same task, or once the quote settled, is a Stacked one whose
emails wait on their cards; `quote_for(task)` is the family's newest such quote, a `Funding`
with its mailbox, emails, days and the most people it reaches, its largest line but companies); `outside(funding,
campaign)` says when the campaign is not the one it names (another sender, more emails, longer,
more people); `funded_send(call_id)` finds the campaign behind the email a campaign operation
sends, and `authorizing(call_id, kind, effect)` the quote as the gate before a sales card runs reads it, for an
email of that operation's own recipient from the quote's mailbox within the quote. Every email a
funded campaign sends carries the footer, added by `SendEmail` from that record (the card's
`footer`, after the signature in `integrations.email_format`, `mime`, Gmail and Outlook), never
from an argument; a Stacked campaign's goes as written. `launched(quote_id)` is the campaign it funds
with an email accepted (`campaign_messages.accepted`): from then `covering` refuses the quote, so
a later lookup needs a new quote, and the next `settle_ended` settles it ("The campaign launched,
so Atlas settled"). A reply asking to stop (`campaign_replies.triage` `opt_out`) leaves the person
out on their Rolodex page (`by: them`, why their quote; the page made when they have none) and
keeps their name at their company as the campaign found them (`left_out_people`), so a later find
by name drops them before any lookup; and
`UpdateCampaignReply` then takes them out at once of every owned provider campaign still to email them (`connections.campaign_opt_outs`: the lead deleted in its bound owned
workspace, the kept roster without them and the opt-out in that campaign's events, so it sends on
to everyone else and its next check doesn't pause it; no card or scope check, as honouring an
opt-out only sends less), while one from the user's own mailbox skips them at its next send.
Atlas mailboxes (Glossary: Atlas mailbox) are bought in the Profile's Atlas-supplied Instantly
workspace, its key kept as any connection's (`integrations.tokens`) on a connection marked
`atlas_supplied` (`202610160900_…`; a rebuild of `connections` keeps the column), which the
operator sets with `atlas instantly-workspace set` (`atlas/instantly_workspace.py`, the key on
stdin, tested with one read first; again replaces it: a new key for the same workspace at any time,
another workspace refused, `WorkspaceInUse`, while Atlas mailboxes bought in this one haven't
ended or an order there is unsettled, `store.atlas_mailboxes.not_ended_in`). `store.connections.list_connections` never
lists it, so no page, tool or source of the user's reaches it, a user's own Instantly stays apart
(its own `account_key`), and `connection.remove` refuses it; `connections.reach.atlas_supplied`
reaches it for Atlas's own use. A quote's `mailboxes {months, domains, check}` and its Atlas
mailboxes and Mailbox domains lines (`STEPS`' checked steps, a month and a year each:
`per`, `periods`; `listed_each` the price list's price it was made with, which `stale` compares)
are made by `approvals.mailbox_quotes` from the supplier's free price check of the exact order of
pre-warmed domains (`integrations.instantly_orders`), the price list's markup on top (none now);
`with_months` reprices them for other months, the check standing (`approval.quote_months`), and
`for_revision` checks a new count afresh for Change in words. Pay then orders them, once
(`approvals.mailbox_orders.order`, from `approvals.execute`): `store.atlas_mailboxes` keeps the
order (`atlas_mailbox_orders`, one a quote: asking, unknown, placed or failed) and each mailbox
(`atlas_mailboxes`: address, domain, order, months, `ends_at`, state ordered, ready, ending or
ended, whether it is `named` for the user), `202610160901_…`. Placed, its months and domain years
are charged at once at the supplier's price, in the write that records it placed (only an order
asking or unknown moves to placed, unknown or failed, so a placed one is never charged again),
never past their lines, never refunded, and each sending account is renamed for the user
(`store.users_name`: `config.rep_name`, else the Account's sign-in name; with none the mailbox keeps its name; naming never raises, so it never undoes a
purchase). An order whose answer was lost is unknown: its quote doesn't settle (`unsettled`), and
the API's mailbox looks (`look_again`, a minute on, and a minute after each look; run beside
the pass loop by `api.task_recovery.follow_mailboxes`, never in it, so a supplier slow to
answer holds up no other task's recovery) read the
workspace's orders: found (by its domains, each sold once), it was placed, charged at its quote's
price check, as Instantly lists no price with an order; lacking it `ABSENT_LOOKS` (3) looks in a
row (`atlas_mailbox_orders.absent_looks`, `202610161100_…`), it is proven absent and asked again
once (the same domains, which can't be bought twice); that second ask refused (its
domains sold, perhaps to the first ask) makes it unknown again, looked for as before; proven absent
again, it is looked for slowly (`LOOK_SLOWLY_AFTER`, a quarter of an hour), its hold kept and the
card saying so once, until `LOOKED_FOR` (a day) after it was first asked: found meanwhile it is
recorded and charged at its quote's price check as any found order, else it failed. At start an
order left asking is unknown, and a quote paid with no order begun (the engine stopped between
Pay and the order) gets one, unknown and never asked (`atlas_mailboxes.recovered`), so it is
looked for, then ordered once. The receipt's mailbox lines are bought of quoted, with
`mailboxes_end_at`.
A campaign Atlas runs from Atlas mailboxes: a quote buying them whose `sending` names no mailbox
sends from them (`sales_quotes.atlas_sending`, `{atlas_mailboxes: true, emails, over_days}`; Change
in words keeps it so and refuses a revision buying none). Its `stackless_campaigns.Funding` then
carries the addresses bought (`atlas_mailboxes`) and the workspace they were bought in
(`connection_id`, the order's); `UpdateCampaign` plans a campaign naming no sender to send from
every one of them there (refused while none is bought), `outside` holds it to sending accounts
among them in that workspace, `from_atlas_mailboxes(campaign)` is its quote while it does, and
`atlas_run(call_id)` the campaign and quote whose campaign operation `call_id` is. Only such an
operation reaches the Atlas-supplied workspace (`tools.instantly.workspace`, `atlas_workspace`);
what it bound there (its `instantly.send` card, its provider queue) is reached by
`connections.reach.reach_bound` (Approve, `CheckCampaignMailbox`, `EditInstantlyCampaignQueue`, Stop's pause).
`LaunchCampaign` makes and launches it there only once every one of the quote's mailboxes is
ready (`approvals.mailbox_readiness.readied`: the workspace's `GET /accounts` lists it active, its
warm-up active and its setup done, `instantly_orders.sending_accounts`; any not yet named for the
user is named first; `store.atlas_mailboxes.ready`); until then it makes nothing and its task waits
(`tasks.pause`, wait reason `mailboxes`, which the harness keeps), and the API's mailbox look
(`mailbox_readiness.look`, `READY_LOOK_AFTER` after placing and as often after while any is
getting ready, the order's `look_at`) carries it on (`tasks.wake_waiting`) once every one is, the
card saying how many are ready (`readiness`, published as more are) and then so. Still not all
ready a day after Atlas asked for them
(`mailbox_readiness.SLOW_AFTER`; ready-now mailboxes are meant to be ready at once), the look
tells the user once (`atlas_mailboxes.told_not_ready`, `202610161401_…`) how many are ready, in the
chat Atlas speaks of them in once it isn't replying, with a notification
(`mailbox_ends.say`), and keeps looking: an operational notice, not a sending rule. The Instantly campaign of any campaign a quote funds ends every email's
body with a blank line and the footer (`campaign_launch.provider_preparation`, from the user's
business address, refused without it), never in a lead's variables, so no draft writes or removes
it; a Stacked campaign's body is its drafts alone. The gate before a sales card runs reads the quote for making
(`tool.action` of `CreateInstantlyCampaign`) and launching (`instantly.send`, `launch`) by that
operation in that workspace from those mailboxes alone (`authorizing`, given the card's
connection), so both go with no card when it covers them (otherwise each stays on its card); `launched` counts its launch having gone through (the
binding's launch operation completed, its card sent), so the quote settles then. Replies, bounces
and stop-on-reply are the existing provider checks (`CheckCampaignMailbox`) in that workspace.
`sending_from(addresses)` lists the campaigns, not stopped or finished, sending from any of those
Atlas mailboxes (what ending them pauses). A later quote naming no mailbox and buying none sends
from the Atlas mailboxes the user already has in that workspace and that haven't ended
(`store.atlas_mailboxes.owned`; `sending.owned`, the addresses, made by
`sales_quotes.owned_sending`), buying none of them again; readiness gates it as above, and once an order's
mailboxes are all ready every task waiting to send from any of them carries on.
Renewal and ending (`approvals.mailbox_renewals`, `approvals.mailbox_ends`,
`store.atlas_mailbox_renewals`, `202610161000_…`): each placed order has an engine job of its own
(`store.atlas_mailboxes.job_of`, first due `RENEW_BEFORE`, a week, before its mailboxes end). Then
it posts one renewal quote of its own for that end (`atlas_mailbox_renewals.offered`, never a
second by itself, nor one while a renewal the user asked for waits; `202610161300_…` let an end
have several, `asked` saying which the user asked for) in the
chat that bought them (that chat deleted: the newest chat a renewal quote of theirs is in, else a
chat Atlas starts, "Your Atlas mailboxes", with a finished task of its own for the notification,
`store.tasks.posted`, which the user writes in as in any chat), once no run is going there: an Atlas reply of its own
(`DisplayMetadata.posted`) with the step `ProposeMailboxRenewal`, the card and its approval
notification (`store.notifications.card_posted`, shown while the card waits and opening it; what
Atlas only says by itself, mailboxes slow to get ready or ended, never notifies). Its payload's `renewing` (the order, the end it renews, the months
paid so far, the mailboxes and domains, the unit prices it was made with, `until`) and its lines,
the mailboxes for the months chosen and, when those months reach a domain year not yet paid for,
the domains for each, are priced from the price list's dated `instantly_mailbox_month` and
`instantly_domain_year` entries in effect at the user's price (the supplier prices no renewal), its
`expires_at` the mailboxes' end (stale sooner only when a price changes). The months buttons
reprice it in place (`with_months`), Change in words prices it afresh (`revised`, months only).
Pay and renew (`mailbox_renewals.pay`, from `approvals.execute`) holds the maximum, charges both
lines at once (provider `instantly`, never refunded), moves the order's live mailboxes' `months`
and `ends_at` (`store.atlas_mailboxes.renewed`: calendar months from the first Pay) and the job
with them, and records what it renewed (`atlas_mailbox_renewals.paid`), in one write; the quote
settles at the next look, its receipt's mailbox lines what it renewed (`mailbox_orders.bought`)
and `mailboxes_end_at` the new end. Instantly bills Esoteria monthly until mailboxes are
cancelled, so renewing asks nothing of it. At the end unrenewed, in one write: a waiting renewal
is withdrawn (each one waiting, `mailbox_renewals.waiting`), every campaign `sending_from` them
is paused (`campaigns.pause_for_safety`), the
mailboxes are `ending` (`store.atlas_mailboxes.ending`; `LIVE` is ordered or ready, so an ending or
ended mailbox is never ready, never `owned`, never in a `Funding`) and what to tell the user is kept
(`atlas_mailbox_notices`: in the chat Atlas speaks of them in, as the renewal's, that they ended
and which campaigns paused, in each other paused campaign's chat that it paused and why; a notice
whose chat is deleted before it is said is said there instead); then each campaign pauses at the supplier
(`connections.campaign_controls.pause`), the words are said in each chat not replying (a posted
reply, never a notification: no card waits on the user) and the supplier cancels the mailboxes
(`instantly_orders.cancel`, its ordered mailboxes read first so a cancel that went is never asked
again; a failure raises, tried again on the job's backoff), which deletes their Unibox mail there;
each is `ended` once the cancel answers it cancelled or the supplier no longer lists it, any still
ordered there raising `NotEnded` to be cancelled again on the job's backoff; then the job rests. The replies Atlas brought in stay in Atlas.
Until they end, the user can ask for the renewal quote again whenever none is waiting (one they
dismissed, or whose Pay failed): `ProposeMailboxRenewal` (`mailbox_renewals.asked_for`, priced
the same way, a card beside its step in the chat the user asked in, `asked` true).
What Atlas is told of it follows the same checks: no prompt section says it (the runs offered
`ProposeSalesQuote` read v2's prompt, which never did; `docs/guides/harness/main-instructions.md`); the four
using-guides (`skills/using-sales-quotes`,
`using-atlas-lookups`, `using-business-address`, `using-atlas-mailboxes`) require its tools, and
every other skill says it runs only where it is offered for this user.
See `.scratch/stackless/spec.md` and
`docs/adr/2026-10-15-stackless-work-is-paid-from-an-atlas-balance-at-supplier-cost.md`.

Unknown lookup outcomes never charge the user. `sales_quote_lookups.supplier_records` separately
keeps their possible supplier usage against the Profile's monthly share, including on restart;
definite refusals release it. See `docs/adr/2026-10-16-unknown-lookups-retain-supplier-allowance.md`.
A pending quote becomes stale on changes to either user price or supplier cost; checked mailbox
lines retain both listed prices separately from the supplier's simulated-order prices.
Per-person lookups recheck current exclusions after any rate wait and before supplier dispatch.

Full Blitz capability coverage is defined in `.scratch/blitz-capabilities/spec.md`. The pinned
request catalogue (`integrations/catalogues/blitz.json`, 2026-10-16) exposes 19 operations
through concrete data partner tools (`research_and_lookups.PARTNER_DATA`) in chat and children, alongside the four finders; the supplier's clock and changelog are not offered.
`integrations.blitz_data` validates metering before charging through the existing quote claims;
`jobs` and `enrichment` are additional quote steps. Full results live in
`store.atlas_data_results` and can be read in bounded free pages; native people/company lists
remain available to campaign tools. The free status shares rate and Stop fences but
need no quote. Status shows only the Profile's share, never the shared supplier account.
