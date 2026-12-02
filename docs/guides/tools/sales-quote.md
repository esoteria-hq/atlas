# Sales quotes and Atlas's own lookups

Atlas's own work on a Sales quote, mailbox renewal, per-person lookups and the data partner tools. Moved from `atlas/tools/AGENTS.md`.

- `sales_quote.py`, `atlas_search.py` and `atlas_lookups.py`: Atlas's own work on a Sales quote
  (Stackless; Glossary: Sales quote, Quote card, Company list; `approvals.sales_quotes`), in chat;
  the lookup tools also in its Subagents (`toolsets._ATLAS_LOOKUPS` in `child`, kept for a
  Subagent only while its task family has a paid quote), which share the quote's hold, as
  `covering` covers the task family; every one offered only while
  `blitz.lookups_configured()` (the server's `BLITZ_API_KEY`, a price list pricing
  `blitz_result`, and the Profile's `blitz_share:`, the operator's share of Esoteria's one key:
  `requests_a_second` and `records_a_month`). `ProposeSalesQuote {who, lines: [{step, most}]}` (a card
  tool, so it takes `heading`) proposes a `sales.quote` card the engine prices from
  `config.price_list()`; any figure in the call is left out, a step without a price refuses,
  `most` is 1 to `prospects.max_per_list`, a plan of only `research_and_writing` (free) refuses,
  and a maximum past the balance, past what the Blitz share has left this month, or while
  Atlas's lookups are paused, still proposes, its Pay held back. It answers the model the plan as
  priced (`quoted`, with why Pay is held back) apart from `message`, which the step above the card
  shows the user too and so states none of the months and figures the card owns and later changes
  (the months buttons, Change in words). For a campaign Atlas runs from
  the user's own email it also takes `sending {mailbox, emails, over_days}`: one of the user's
  connected Gmail or Outlook mailboxes (another is refused, naming theirs), the emails each person
  gets and over how many days, as the user said or the model chose (no fixed pace or count beyond
  what a campaign plan holds); the card names the sender and sequence and previews the footer.
  For Atlas mailboxes it takes `mailboxes {count, months}` (how many and for how many months, as
  the user said or the model chose; any whole numbers, 1 or more, that the Atlas balance covers:
  no fixed most, `mailbox_quotes.paid_months`),
  and then may give no `lines`: the engine takes pre-warmed domains for sale until their
  mailboxes come to `count` and prices exactly that order by the supplier's free price check
  (`approvals.mailbox_quotes.offer`), its Atlas mailboxes line a month each and its Mailbox
  domains line a year each, any figure in the call left out. It proposes nothing, saying so,
  where Atlas mailboxes aren't switched on (no Atlas-supplied Instantly workspace, or a price list
  without `instantly_mailbox_month` and `instantly_domain_year`), when too few are for sale, or
  when the price check fails ("can't quote them": never a guess). A campaign quote naming no
  mailbox and buying none sends from the Atlas mailboxes the user already has that haven't ended
  (`store.atlas_mailboxes.owned`, `sales_quotes.owned_sending`: the card's "From your 4 Atlas
  mailboxes"), buying and charging none of them again; with none, it is refused as before.
  Without the user's business address it proposes nothing and answers `needs_business_address`
  with words to ask the user once for their company name and postal address;
  `SaveBusinessAddress {company, address}` (`business_address.py`, chat, offered with
  `ProposeSalesQuote`) saves the answer (`atlas.business_address`), after which the quote is proposed
  again and never asked for again. Discovery links these tools to their using-guides (`discovery_tools._GUIDES`:
  `using-sales-quotes`, `using-business-address`, `using-atlas-lookups`, and
  `using-atlas-mailboxes` for `ProposeMailboxRenewal`), each of which lists its tools in
  `requires_tools`. Once paid, the task finds, plans the campaign from that
  mailbox (`UpdateCampaign`, whose default requirements then leave verification out unless the
  plan names it), writes each person's emails (`UpdateCampaignPerson`) and sends them
  (`SendCampaignMessage`) with no other card: the gate before a sales card runs (`harness.request_scope`,
  code) reads the accepted quote from the server's records (`stackless_campaigns.authorizing`)
  and launches only what it covers; anything else waits on its card. `SendCampaignMessage`
  refuses a funded campaign's send before reserving anything while the business address is
  missing. The user's Change in words
  revises the card itself, the engine pricing the new plan (`approvals.revising`), and a day
  after it was priced, or once the price list changes, the quote goes stale until changed or
  quoted again. Its steps are `companies`,
  `people`, `work_emails`, `phones` (only when the user asks) and `research_and_writing`; its
  `mailboxes` and `domains` lines come from `mailboxes`, never from a line. It
  answers the card's `approval_id` and which tool finds what; the run ends waiting on it, and
  the user's Pay and start carries the task on by itself (pressed while Atlas is still replying,
  once the reply ends). Every lookup tool first passes `atlas_lookup_gate.gate` (Blitz on, and
  `sales_quotes.covering` the task's step with room left), else refuses asking nothing; each
  Blitz call goes through `asked`, which claims its room on the line first (`sales_quotes.ask`),
  so the task's Subagents asking at once together never pass it, and is charged with `charged`
  (the records Blitz counted at the line's price; an empty search or a miss counts none). A call
  whose answer was lost (timed out, cut off, a 5xx: `BlitzError.unknown`) is recorded uncharged,
  which Esoteria absorbs, and asked once more; a refusal, or a second loss, stops it uncharged,
  keeping what was charged before and saying so; after the user's Stop nothing more is asked; a
  call past the quote's maximum is neither charged nor kept. Before asking, each call keeps to the
  Profile's Blitz share (`approvals.blitz_share`): it waits its turn within `requests_a_second`,
  every run's requests in the process counted together (`Blitz.sent`, `blitz.rate_limit`; the
  wait through `Providers.wait`, ended by Stop), and claims no more than the records the share
  has left this month, stopping uncharged once none are ("it starts again on November 1"). Blitz
  busy (its 429, `BlitzError.wait`: its Retry-After, else 60 seconds) is waited on as long as it
  asks, the step showing "Waiting on Atlas's data partner", and asked again, at most three times
  and two minutes each, uncharged; longer, or busy a fourth time, stops it. Blitz's 402 (the key's
  allowance used up, `BlitzError.used_up`) pauses Atlas's lookups for an hour, every quote's
  (`store.atlas_lookup_pauses`): nothing more is asked or charged, each tool says so, and the
  quote's receipt says its lookups paused. Once the line has no room, the rest
  is refused with "propose a new quote for the rest" (the people past it counted; a search asked
  for more than the room finds that much and says so, `rest_needs_a_quote`); a new quote the user
  dismisses leaves what was found and charged as it was. `FindProspectCompanies {name, filters…, hiring_for?,
  hiring_within_days?, most?}` (`atlas_search_schema.COMPANIES`: industries, keywords, sizes,
  headcount, headquarters, funding stage and year, total funding, revenue) asks Blitz's company
  search, or its hiring search when it names jobs (which takes no funding or revenue, refused),
  a page of up to 50 at a time (`atlas_lookup_gate.search_pages`) until `most` or the line's
  room, and keeps what it found as a company list (`store.company_lists`), answering its id,
  name, found, charged and first rows. `FindProspects {name, companies?, per_company?,
  titles?, levels?, departments?, person_countries?, person_cities?, recent_hires?, company
  filters…, most?}` asks Blitz's people search at the company list's companies, 50 a request,
  or at companies the filters match, or anywhere; with `per_company` (at most 50) at each
  company in turn the employee finder (by level, department, country), or a people search at
  that one company when titles or cities narrow it. The people found, each once, go on a new
  prospect list with source `blitz` (`make_list`, as `FindApolloProspects` keeps Apollo's: anyone the
  user left out never kept), answering like `FindApolloProspects`. `FindProspectEmails {people: [{name,
  linkedin, title?, company?}], name?, ask?}` or `{list}` puts the people on a new list with
  source `blitz` (or takes the list named), anyone the user left out dropped first (`make_list`,
  `drop_left_out`), and looks up each kept row with a LinkedIn profile and no email yet, at most
  the line's room, in order: Blitz's `work_email`, the charge, then the row's email and status
  (`from_atlas_data_partner`, or `not_found`) written at once. `FindProspectPhones {list}` does
  the same with Blitz's `phone` for each kept row in the US (its place ends in the US) with a
  LinkedIn profile and no phone asked yet (`rows_without_phone`, `write_phones`). Both answer
  looked up, found, not found (free), charged, left out, rows without a profile (and for phones
  those outside the US) and those past the quote, with the list's first rows. None names Blitz
  to the user.

- `atlas_mailbox_renewal.py`: `ProposeMailboxRenewal {months?}` (chat; offered only where
  `mailboxes_priced`: Atlas's lookups on and the price list pricing `instantly_mailbox_month` and
  `instantly_domain_year`; its guide `using-atlas-mailboxes`) proposes a fresh renewal quote when
  the user asks to renew (`approvals.mailbox_renewals.asked_for`): a card beside its step for each
  purchase whose mailboxes haven't ended and have no renewal quote waiting (pending or being
  paid), priced from the price list as the one Atlas posts by itself a week out, which shows under
  the same step name, for `months` or one; it answers `approval_ids`, the months and figures as
  priced (`quoted`) and the step's words (`message`), which leave those to the card. It refuses
  in words while a renewal already waits on its card, once the mailboxes have ended (or there are
  none), for months that aren't a whole number, 1 or more, or while the price list
  prices none today. So a renewal the user dismissed, or whose Pay failed, can be asked for again.
  `ProposeSalesQuote`'s `mailboxes` buys new ones and never renews.

Per-person Atlas lookups recheck exclusions immediately before every supplier call, including
after rate waits. Unknown attempts remain free to the user but reserve possible supplier usage
against the Profile's share; retries require remaining allowance. Incomplete provider lead
listings cannot establish absence or clear durable opt-out retries.

`atlas_data.py` registers the 19 pinned Blitz operations as concrete data partner tools (`FindPartnerPeople`, `GetPartnerWorkEmail`, ... `research_and_lookups.PARTNER_DATA`), with
the full supported request schemas from `integrations.blitz_catalogue`, in the `atlas-data`
namespace. GetDynamicTools advertises `using-atlas-lookups`; CallDynamicTool still checks the
task's offered catalogue. Paid
operations pass `atlas_lookup_gate` and validate their result/metering with `blitz_data` before
charging. Job searches use the `jobs` quote line; profiles, reverse lookups, company/domain
resolution and employee analytics use `enrichment`. Other searches/email/phone operations use
their existing lines. Each reads one page, clamps to paid room and retains continuation data.
The free status (`GetPartnerStatus`) shares rate and Stop checks but needs no quote; the supplier's clock and changelog are not offered. Never expose the shared
account id, plan or remaining pool to a user. `ReadPartnerResult` reads complete Profile-local
answers in character pages, without a network call or charge; `atlas_data_lists` creates native
people/company lists and rechecks known exclusions immediately before per-person dispatch.
