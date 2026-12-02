# Campaigns and Instantly

Instantly's reads, drafting and launching a campaign, Stacked business workflows, retained campaigns and opt-outs. Moved from `atlas/tools/AGENTS.md`.

- `instantly.py`: Instantly, reads only, in chat and Compose. Each Instantly tool reads one
  workspace: `workspace` names it (its name as Instantly gives it, any case), else the user's only
  one; with several and none named it asks which, naming them. `ListInstantlyCampaigns` lists the
  workspace's campaigns in Instantly's order, an AI Sales Agent's among them (every campaign
  read sends `include_ai_sales_agent_campaigns`: Instantly leaves them out otherwise), 25 by
  default and 100 at most (narrowed by `status`:
  draft, active, paused, completed) with their status in words and their numbers from one
  analytics read (`connections.instantly_reads`: leads, contacted, sent, opened, replied, which
  is people who replied, `reply_count_unique`, bounced, unsubscribed); with `campaign` (its
  name, words in it or its id) it reads that one: its numbers, its sequence (each step's subject
  and words as plain text, `then_wait_days` before the next), sending accounts, when it sends,
  daily limit and stop-on-reply. A name matching several campaigns is asked about, an exact name
  winning. `ListInstantlyReplies` reads the emails leads sent back (`GET /emails`,
  `email_type=received`, `mode=emode_all`: the Unibox's Others tab too), newest first, 20 by default and 50 at most, narrowed by `campaign`,
  `person` (the lead's email), `unread`, `after` and `before` (the user's timezone), each with the
  person, the address it came from when that differs, its campaign's name, the subject, the time
  on the user's clock, unread, an auto-reply flagged, its words as plain text (HTML made text by
  `integrations.mail_text`) and the sending account it came back to; a `cursor` reads on. Words
  are cut to 4,000 characters an email (a page's replies share 32,000), saying how many more,
  and a cut page is saved whole (`saved_whole`). `instantly_api.py`: `SearchInstantlyMethods` and
  `RunInstantlyMethod`, chat only (Compose gets Instantly's reads), over Instantly's catalogue (`integrations.instantly_catalogue`,
  `catalogues/instantly.json` built from Instantly's published OpenAPI description by
  `scripts/build_instantly_catalogue.py`: old Atlas's 66 methods, each method's reads from the
  scopes Instantly lists for it, so `POST /leads/list` reads). A read runs at once through
  `Reach.instantly()`; a change goes only as `instantly_changes.allowed` lets it, enforced in
  code: `pauseCampaign` on a campaign Atlas made (`store.made_campaigns`, for that connection),
  within requested scope whatever its status; `patchCampaign` and `bulkAddLeads` (by `campaign_id`, never a
  `list_id`) on one Atlas made that Instantly says isn't sending (draft or paused, read first,
  `instantly_reads.NOT_SENDING`) and has no launch card waiting (`launch_cards.waiting_launch`:
  "dismiss it first", so Approve launches what the card shows). These non-sending changes also
  retain exact receipts with the pinned workspace and revalidate campaign state at execution;
  covered non-sending preparation may execute after scope verification, while Needs approval
  retains Apply.
  `activateCampaign` on one Atlas made, and `bulkAddLeads` on one Instantly says may be sending
  (any other status), are `instantly_changes.Sends`: the call proposes the `instantly.send` card
  through `LaunchInstantlyCampaign` (`propose_launch`, `propose_adding`) and returns at once.
  An edit takes only the fields Instantly's PATCH lists, nothing anywhere named `status` or
  `activate`, keeps the name starting "Atlas: ", stop-on-reply as config says, and sending
  accounts the workspace has (`GET /accounts`); leads added always skip the workspace
  (`skip_if_in_workspace` set, refused when false), never verify emails on import (it spends
  Instantly's credits: `verify_leads_on_import` with any value Instantly might read as yes,
  anywhere in the body, is refused), and anyone the user left out is dropped and named
  (`connections.instantly_leads.without_left_out`, the one check every add and launch makes). `createCampaign` points
  at `CreateInstantlyCampaign` when the session has it, and any change to a campaign Atlas
  didn't make, or any other change, is refused in words with nothing sent. Deleting anything,
  Instantly's API keys, and changing sending accounts or their warm-up are refused by name and
  never in search results. Search results use `api_catalogue.described`, plus
  `apply_when` describing the three changes' prepared receipts when review is required,
  and a long answer `saved.answered`, as
  the Google and Microsoft pair do.

- `instantly_draft.py`: `CreateInstantlyCampaign`, chat only. It takes a prospect list (id or
  name), a `name` (made "Atlas: <name>", never "Atlas: Atlas: …"), the `sequence` Atlas wrote
  (1 to 10 emails: `subject`, needed on the first, empty on a follow-up to send it in the same
  thread; `body` as plain text, made HTML with `<br/>` by `connections.instantly_drafts.as_html`;
  `then_wait_days`, default 3), the user's `sending_accounts`, and optionally `daily_limit`
  (default 30 per sending account), `send_days`, `send_from` and `send_to` (default Mon-Fri
  09:00-17:00) and `workspace`. Everything is checked before anything changes: the list has kept
  people with an email, and each sending account is one the workspace has (`GET /accounts`);
  given none, it answers the workspace's accounts with their status and asks the model to ask
  the user, making nothing. The schedule is in the user's timezone (UTC when unknown, and said),
  as the zone of Instantly's list that keeps the same clock (`integrations.instantly_zones`),
  stated in `sends`. An exact receipt pins the workspace, accounts, sequence, schedule and
  prospect-list digest; changed inputs require a fresh receipt. After scoped Stacked authorization
  or the applicable Apply decision,
  `connections.instantly_drafts` makes the campaign (`POST /campaigns`:
  Instantly makes it a draft, so nothing sends; stop-on-reply from `config.instantly()`, never
  an argument), records it in `store.made_campaigns` at once, and adds the list's kept rows with
  an email 1,000 a call (`POST /leads/add` with `skip_if_in_workspace`), never anyone the user
  left out; a last name still hidden (`We***r`) is never sent as the lead's (`lead`). The answer counts who was added and who was skipped by why (already in the
  workspace, in Instantly's words for each of its counts; left out; without an email), each
  with the first 5 names. Instantly refusing the campaign makes nothing; adding stopping part
  way says the campaign was made and how many were added, to check in Instantly. Nothing is
  ever activated.

- `instantly_launch.py`: `LaunchInstantlyCampaign`, chat only, takes a `campaign` (its name, words in
  it or its id, as `ListInstantlyCampaigns` finds one) and `workspace`. A campaign Atlas didn't make
  (`store.made_campaigns`) is refused before any card; one Instantly says is active
  is answered "already sending", one in any state but draft or paused "Atlas won't launch it",
  and one with nobody in it (analytics' `leads_count`) "add people first", all in words with no
  card. Otherwise it proposes an `instantly.send` card (`approvals.propose` with
  `account=` the workspace's name, which a key connection's address isn't) and returns at once,
  saying how many people and emails and that nothing was sent. The card's payload
  (`approvals.launch_cards`: `launching`, `adding`) is the campaign as Instantly holds it when
  proposed: the workspace, its name and status in words, how many people (everyone in it for a
  `launch`; those added for `add_people`, with the `/leads/add` body and the emails left out),
  every variant of each email of its sequence (subject and plain words, the days waited after
  it), `cc` and `bcc`, sending accounts, schedule in words (then "From …" and "Until …" when it
  has dates), daily limit and stop-on-reply. A launch also reads the campaign's leads
  (`connections.instantly_leads.campaign_leads`: `POST /leads/list` by campaign) and names on the
  card, and in the tool's answer, anyone in it the user left out, and records a fingerprint of
  what the card shows (`as_proposed`, the emails' HTML and who is in it by email included). It is approved or dismissed as
  it stands: no edits. Approve, without the model: a `launch` reads the campaign and its leads
  again and fails without activating when anyone in it is left out (named: remove them in
  Instantly, which Atlas can't do) or anything the card shows changed ("The campaign changed
  after the card was made: its daily limit. Nothing was sent."); else it posts
  `/campaigns/{id}/activate` once, then reads the campaign back for the card's `outcome` ("Sending:
  “Atlas: Germany” is active.", else the status Instantly gives, or that it couldn't be read back);
  `add_people` drops anyone the user left out since, adds the rest with `skip_if_in_workspace`,
  and words who was added and who wasn't, by Instantly's reasons. Instantly refusing (a 4xx)
  fails the card in its words ("Nothing was sent."); a request cut off, Instantly failing on its
  side (a 5xx, `errors.may_have_done`), or a restart while sending, ends it `unknown`
  (`launch_cards.UNKNOWN_SEND`: check the campaign in Instantly). Requested pausing of an owned
  campaign may execute through scoped `RunInstantlyMethod`, even while a launch card waits;
  Needs approval retains Apply.

## Stacked business workflows

See `docs/specs/2026-10-13-atlas-stacked-business-workflows.md`. The business library and provider
guides load through the existing skill catalog. Discovery links guides without granting access;
SearchAppActions can restrict to the user's app/connection. Completed successful RunAppAction
results can supply SaveAppProspects through explicit observed field paths. Source-native IDs
remain separate from Apollo IDs; rows are not Rolodex people.

Requested Stacked effects use existing action receipts. A separate scope decision reads the
server-created exact effect, authenticated directions and account; only its `proceed` runs
the card (`docs/adr/2026-10-16-the-safety-check-reads-four-origins-and-answers-four-decisions.md`), never anything a tool argument says. Ownership, corrections, Stop, current exclusions, denial
and unknown effects remain enforced. Connected research/preparation credits can execute;
outbound communication, campaign sends, launch/enrollment and finance/protected work retain
their exact action review. Supported ordinary edits go at once (`action_decision.edits`); Needs approval
preserves the card. Unknown generic effects remain conservative.
Generic launches with unverifiable recipient coverage cannot bypass current exclusions.
A campaign Atlas runs on an accepted Sales quote from the user's own mailbox is an Atlas-funded
send: the gate before a sales card runs recognises its quote from the server's records, never a
tool argument, and launches the emails it covers (`store.stackless_campaigns`); any other keeps
its card. One from the Atlas
mailboxes a paid quote bought (`approvals.mailbox_orders`), or the user's own that a later quote
names, is made and launched by `LaunchCampaign` in the user's Atlas-supplied workspace, the quote
authorizing both with no card (what its steps, its cards, the workspace's answers and
`CheckCampaignMailbox` say there never name the supplier: `atlas.supplier_words.unnamed`
speaks of Atlas's mailbox partner, and `step_words` of "a campaign from your Atlas mailboxes"),
once every one of those mailboxes is ready
(`approvals.mailbox_readiness`); until then nothing is made and the task waits for them (wait
reason `mailboxes`). Its campaign body carries the footer. An Atlas mailbox ending or ended (its
end reached unrenewed: `approvals.mailbox_ends`) is never ready and no quote funds sending from
it, so no campaign launches or reaches the workspace from it again.
Automatically executed sales preparation is recorded in `requested_actions` in the approval
transaction, just as ordinary edits are; its internal receipt does not become a review card.

## Retained Stacked campaigns

campaign_plan/progress/prepare retain current intentions and sourced per-person/sequence work. RunCampaignStep uses selected preparation routes; campaign_send/launch own mailbox/Instantly slots, current revision/account/evidence/timing fences and exact receipts. EditInstantlyCampaignQueue only corrects a bound paused owned queue from current drafts under private requested scope; it may remove its owned excluded recipients, while general provider deletion remains refused. Never recreate lost leads or reset accepted steps. CheckCampaignMailbox polls authenticated events with pagination and pauses unsafe owned queues; UpdateCampaignReply retains sourced judgments/private drafts; campaign_log/retry preserve exact actual-event logging receipts. SearchCampaignOutcomes is a bounded retained read for permitted briefs. Failure/uncertainty must remain top-level for harness reconciliation. All future checks reuse routine (with a goal) and UpdateRoutineProgress; no alternative scheduler.

Campaign CRM activity recording uses selected native HubSpot/Salesforce/Pipedrive accounts, exact observed contact identities and durable per-account receipts. Actual sends/replies and missing people are reconciled independently of outreach; pending CRM updates appear in the existing Task panel. Current requested scope, ownership and Stop fences apply. See `docs/adr/2026-10-14-campaign-activity-keeps-the-selected-crm-current.md`.

`connections.campaign_opt_outs` removes an opt-out from every bound owned provider queue,
Stacked or Stackless, on reply triage or a provider opt-out status. Removal failures pause
the affected queue; retained exclusions and rosters drive retries after the originating task ends.
Campaign corrections encode provider sequence bodies with `instantly_drafts.as_html`, the same
as initial creation, preserving the required footer's text and line breaks.
