# The apps table

SearchAppActions and RunAppAction for every app of the apps table and the native sales apps, and sales-only access. Moved from `atlas/tools/AGENTS.md`.

Native sales API discovery now follows
`docs/specs/2026-10-16-connected-sales-api-capabilities.md`: SearchAppActions/RunAppAction include
Apollo, Clay, HubSpot, Salesforce, Pipedrive and Instantly. New native effects require exact
review at both tool and transport; Stacked auto-execution cannot bypass that review. Existing
convenience tools and other apps keep their effect rules. Campaign boundaries recognize native
app calls. The using-sales-apis guide and provider guides explain selection and permissions.

Sales-only access is enforced by `sales_policy` in discovery and dispatch, including nested
Salesforce/HubSpot arguments. Owner/team reads, sales drafts/tasks and membership removal are
allowed; administration, purchasing, credentials, schema writes and permanent deletion remain
excluded after exact review. OAuth configuration is in the provider modules; expanded grants
require registered-app setup and reconnect. See
`docs/adr/2026-10-16-sales-access-excludes-administration-and-purchases.md`.

- `apps_api.py`: the shared pair for every app of the apps table, the native sales apps and
  GitHub's MCP server (`sales_apps.every_app`; GitHub's rules: "GitHub through its own MCP server"
  in `docs/guides/tools/github.md`; `docs/adr/2026-10-11-more-apps-share-one-pair-of-tools.md`), in chat, Compose, routines
  (proactive) and subagents (child). An app action (`integrations.app_actions.AppAction`: its
  id, the vendor's words about it cut to 300 characters, its input schema) is the same whether
  it is a tool its MCP server lists or, for an API app, a method of its catalogue; a connection
  does the apps' own work ("apps", `Reach.apps()`: `actions(line)`, `run(line, action,
  arguments)`), and `connections.app_actions.actions(reach)` keeps each connection's actions an
  hour (an MCP server's `tools/list`, every page, read again after; a tool the server adds
  appears by itself, under the same rules; reconnecting refreshes it immediately). An app reached
  through its own API (Copper, Tomba,
  Nutshell, Icypeas, FullEnrich, ZeroBounce, Coresignal, Smartlead: `ApiRoute`) has a committed
  catalogue,
  `integrations/catalogues/<app id>.json`, in the catalogue shape Instantly's has, built by a
  hand-run script from the vendor's published API description (`scripts/build_copper_catalogue.py`:
  Copper's OpenAPI description, which covers its reads, completed from the Postman collection on
  its developer site, each record's body from its schema less `custom_fields`, which old Atlas
  found echoing wipes links; `scripts/build_tomba_catalogue.py`: Tomba's description as its API
  reference pages carry it, less `/usage` and `/logs`, which take no OAuth token, and every
  `webhook_url`; `scripts/build_nutshell_catalogue.py`: each method's OpenAPI description its
  `llms.txt` lists, ids made from the summaries, a body that is one list, a JSON Patch's
  operations, held whole by one argument, `whole_body`, sent with its content type;
  `scripts/build_coresignal_catalogue.py`: its OpenAPI description, an enrich's query object
  spread into its fields, less its id map, whose body is a bare list;
  `scripts/build_fullenrich_catalogue.py`: its OpenAPI description, a list of objects showing what
  each holds (an enrichment's contacts and the `enrich_fields` each asks for), less every
  `webhook_url` and `webhook_events`) or written from its
  documentation where it publishes none (`scripts/build_icypeas_catalogue.py`: Icypeas's methods
  by hand, less each search's `custom` webhook; `scripts/build_smartlead_catalogue.py` with
  `scripts/smartlead_campaign_methods.py`: Smartlead's 140 methods by hand from its pages, its
  campaign status one method there and three here, each always sending its own status
  (`sends`), less its other hosts, webhooks, agency clients, pushing a whole list into a campaign
  and one-off emails; `scripts/build_zerobounce_catalogue.py`: ZeroBounce's real-time API by hand
  from its pages, its batch check taking the key in its body, `key_in_body`, less its bulk file
  API, its allow and block rule changes, its list evaluator and its Warmup API), never fetched at
  runtime. `integrations.api_apps` makes each method an app action (its path, query and body
  parameters as one input schema, path parameters required; the catalogue's `hints`, words a user
  would use such as Copper's "deals", count in search as the vendor's words do) and runs one: the
  path filled by `api_catalogue.request` (nothing steps out of its place), the call refused with
  nothing sent unless it is https to a host the entry names (`ApiRoute.hosts`, read from the
  table at the call), never an HTTP DELETE whatever the sheet says, the user's token carried as
  the entry says (`ApiRoute.auth`: `bearer`, `Authorization: Bearer`, FullEnrich's key too;
  `authorization`, the key as
  the whole header, Icypeas's; `apikey`, an `apikey` header, Coresignal's; `basic`, HTTP Basic
  with the user's login from the connection's settings, `ApiRoute.login`, Nutshell's `email`;
  `api_key`, the `api_key` query parameter after the method's own, Smartlead's and ZeroBounce's,
  taken out of every line httpx logs by a filter on its logger, so no log holds it, or the
  `api_key` field of the JSON body for a method whose catalogue entry says `key_in_body`,
  ZeroBounce's batch check) with
  the entry's own headers (Copper's `X-PW-Application: developer_api`), an argument the method
  doesn't take refused in words (the body fields a method always sends, `sends`, among them; its
  input schema says `additionalProperties: false`, so `RunAppAction` refuses such an argument in
  the same words before anything runs or goes on a card: FullEnrich's left-out `webhook_url`),
  an object in the query spread deepObject-style
  (`filter[status]=open`, Nutshell's filters), the app's refusal as `ProviderError` in its own
  words (its `errors.message`, `message`, `error`, `error_description` or `detail`: 401 a refused
  token or key, busy (`errors.busy`) with its Retry-After, 403, 404, else failed, each with its status
  so a 5xx is known to may have done it), a list answered as `{"items": …}`, the answer headers
  the entry names as fields (`ApiRoute.answer_headers`: Coresignal's `credits_remaining`,
  `next_page_after`, `total_results`, `snapshot_token`), and the fields the entry withholds
  (`ApiRoute.withheld`: Tomba's `secret_token` and `intercom_user_jwt`, Icypeas's Stripe ids and
  links, Smartlead's mailbox passwords and tokens) taken out at any depth before anything sees the
  answer. What an action does is `app_rules.how_it_runs`,
  from the app's sheet in the apps table and the words of its name, never the server's
  annotations or descriptions: `never` (the sheet's never-list, or a name saying delete,
  archive, empty, cancel, buy, purchase, order, checkout, top up, key, secret, token, password,
  credential, user, member, invite, role, permission, billing, invoice, subscription or payment,
  or one of the words the sheet never offers in that app, `App.never_words`: Lusha's webhooks,
  unless the sheet lists it as something else), `reads` (the sheet's free reads), `changes` (the
  sheet's free changes), `launches` and `spends_credits` (the sheet's; on Find people and
  Research every action the sheet doesn't list spends credits; for an app whose sheet lists all
  it offers, `App.only_listed`: GitHub's, every action it doesn't list is `never`), else
  `changes`. `SearchAppActions {query, app, connection, max_results}` reads the
  actions of the user's reachable connections of these apps (optionally one app; one Atlas works
  in with tools of its own, Linear or LinkedIn, is answered with the run's tools for it, found by
  their namespace or needed account, `own_app_tools`, by both of the pair; several
  connections' as one unless connection selects an exact account), drops the never-list, scores the user's words (`app_action_matching`: 3 in the action's name, 1
  in its words, 1 more for two side by side in its name; an app's name said whole, "Store Leads"
  but not "leads" alone, and common words don't count) and answers the best (8 by default, 15 at most) with `app`, `action`, `about`,
  `input_schema` and `runs` (reads at once; connected research/preparation and credit use after
  checked scope; sending, launch/enrollment, protected and unknown generic changes on their
  applicable exact review or refusal), with
  `costs` from the sheet: "1 credit, only when Hunter finds something", "1 credit for each 10 (or
  part of 10) of limit", "1 credit (10 with enrich_mobile or only_verified_mobile)", "for each
  one of data, what its enrich_fields ask for: contact.work_emails 1 credit, …", "no one
  figure: " and the app's words (TheirStack's webhooks), or "unknown: Atlas has no figure for
  it"; with `at_most`, the most results each argument the sheet caps may ask for (TheirStack's
  searches' `limit`: 25); changes, credit use and launches are unavailable in Compose, `connections` (each app
  the user has several connections to: id and account), and
  `problems` (a connection whose actions couldn't be read, in the app's words: a lost sign-in is
  marked to reconnect). With nothing offered and no problems, it names the apps the user could
  connect (`could_connect`: not switched off, not connected, whose tile words fit; the one app
  searched when it isn't connected) with their shelf. `RunAppAction {app, action, arguments,
  connection}` takes an app by id or name, refuses a never-list action by name before anything
  is sent, picks the connection (`connection` as its id, or its account when only one has it;
  with several and none named, it asks which, listing each account and id), refuses an action
  the app's list doesn't have (pointing at search), and holds each argument the sheet caps to its
  cap (`app_rules.capped`: a larger or unreadable number lowered to it, one left out set to it
  where the action's input schema has it) before anything runs or goes on a card. The argument
  saying the user agreed to spend, where an app's actions take one (`App.confirms_spending`:
  SignalHire's `spend_credits_confirmed`), is taken out of every call (`app_rules.unconfirmed`)
  and out of the input schemas search offers (`app_rules.offered_schema`): only the durable cost receipt's
  execution sets it, true, on the call it runs (`approvals.app_spends.run`). An argument the
  app's entry says Atlas never sends (`App.never_arguments`: Gamma's `sharingOptions`) is out of
  those schemas too, and a call giving one is refused by name before anything is sent or goes on
  a card (`app_rules.never_sent`). An app reached only when asked (`App.reached_when_asked`:
  Canva's, whose terms make background reads the user's choice) is found and called in work the user
  asked for or Atlas finishing it (`execution_cards.origin`), and otherwise only in a run of a
  routine the user saved whose accepted `connection_ids` name it; a round, an event, a built-in
  brief or Atlas's own follow-up is refused in words with nothing sent, and search leaves it out
  (`app_connections.may_reach`). A free read
  runs at once; a change, a spend
  or a launch is refused in words in Compose and in any subagent a press starts (whose root
  task's trigger is `compose`). A known scoped preparation effect retains its receipt and may
  run directly; unknown generic mutations prepare review after `within_scope`, then run once
  under the original guard on Apply. Outbound effects never gain direct execution merely by
  being labeled a change. An action that spends credits proposes a cost card
  (`app_cards.propose_spend`: `credits.spend`, work `app.action`, summary "Run Email-Finder in
  Hunter") and retains an exact receipt. Covered research/lookup/enrichment credit use executes
  after scope verification; sends, launches and uncovered effects keep `approval_id` and wait
  for their applicable review or refusal: the payload is the app (`app_id`, name), the action, its exact
  `arguments`, the estimate (`app_rules.cost`: the sheet's credits for each `items_per_charge`
  of the items the call runs on, a part counting whole, the most of those an argument the call
  sets makes costlier (Prospeo's `enrich_mobile`: 10 rather than 1; set is true, or a list or
  object with something in it, at a dot path where the sheet names one: Explorium's
  `filters.business_intent_topics`, 2 rather than 1), the items a list argument's
  length or a whole number argument's value, one when the sheet names none or the call leaves it
  out; or, where the sheet prices each item by what it asks for (`CreditAction.asked_for`:
  FullEnrich's contacts by their `enrich_fields`, a work email 1, a personal email 3, a mobile 10),
  those prices summed over the items, an item asking for none of them its `credits_per_item`;
  None for an action the sheet doesn't list, or says its cost only in words, which the
  payload keeps as `cost_in_words` and the card says as its warning; `up_to` when the app charges
  only when it finds something)
  and the balance from the sheet's free balance read (`connections.app_credits.credits_left`,
  None when there is none or it fails, or answers a negative number: ZeroBounce's -1 for a key it
  no longer takes); for an app whose answers say it instead (`BalanceInAnswers`, Coresignal's),
  what the answer of the last action the user approved there said (`store.approvals.settled_cards`;
  None when that one said none, refused or cut off), the card warning that it is as of then
  (`balance_as_of_last_approved`). An exact estimate over a known balance proposes nothing and says so in
  words; an "up to" one over it proposes the card, warning that it's more than the balance and
  the app may charge less (`app_spends.warnings`). Approve runs `approvals.app_spends.run`
  without the model: the balance read, the stored call exactly once, the balance read again
  (for `BalanceInAnswers`, what the call's own answer says, the credits spent unknown: the drop
  from an earlier answer's balance counts whatever else ran on the account since, a search in
  chat among them); the outcome says the credits spent as
  the balance dropped ("about 1 credit spent", or that the app didn't say), keeps what the app
  answered (words as words, else JSON; past 4,000 characters its start, the whole saved in the
  session's `saved/` for `Read`, as `said` says) and the balance after, and reaches the
  model with the user's next message (`[Cards decided since the user's last message: …]`). A refusal fails it in the app's
  words with whether credits were spent; a call cut off or failing on the app's side (a 5xx)
  ends it `unknown`; a restart mid-call settles it `unknown`, never run again; Dismiss sends
  nothing. An action that launches proposes a launch card (`app_cards.propose_launch`:
  `app.launch`, summary "Run Start-Sequence in Hunter", or "… for 3 people" when it adds people)
  and returns at once with its `approval_id`, so a task or routine leaves it waiting: the payload is the app (`app_id`, name), the action, its exact
  `arguments`, what the app calls what it launches (`called`), the campaign its sheet's argument
  names and how many people its people arguments hold together (`app_rules.launched`: a list by
  its length, words by the addresses or ids in them; None when the launch adds nobody, a start
  sending to everyone in it). A launch adding people whose sheet names the read of its
  campaign's status (`LaunchAction.while_sending`, a `CampaignStatus`: Smartlead's `getCampaign`)
  reads it first, with the campaign the call names: in a status that sends nothing (Smartlead's
  draft, paused, stopped or archived) the call is non-sending preparation with an exact receipt;
  covered preparation may execute after scoped verification, while Needs approval and
  unknown effects retain Apply or refusal;
  in any other, or when the read fails, says no status or the call names no campaign, it proposes
  the card. Approve runs `approvals.app_launches.run` without the model: the
  stored call exactly once, the outcome its words and what the app answered (kept as
  `approvals.app_answers` keeps it, as for a cost card), reaching the model with the user's next
  message. A refusal fails it in the app's words, nothing sent; a call cut off or failing on the
  app's side ends it `unknown` ("check the sequence in Hunter"); a restart mid-call settles it
  `unknown`, never run again; Dismiss sends nothing; it can't be edited. The app's answer comes
  back through `saved.answered` (over 30,000 characters, its start and end, saved whole); its
  refusal (`isError`) in its words, a rate limit with when to try again (the wait ladder as for
  every provider), a lost sign-in marking the connection to reconnect. Hunter's sheet lists its
  free reads (account, usage, Discover, email count, leads and lists, saved searches, sequences),
  its free changes (creating and updating leads, leads lists and custom attributes, upserting a
  lead, creating a sequence, which sends nothing until it starts, and pausing one), its launches (`Start-Sequence`
  and `Resume-Sequence` on the sequence's id, `Add-Sequence-Recipients` with its `emails` and
  `lead_ids`) and never `Push-Leads-To-CRM` (a write into another product) or
  `Report-API-Feedback`; its
  credit actions (help.hunter.io, 2026-10-12): `Email-Finder` 1 and `Domain-Search` 1 for each
  1-10 emails of `limit`, only when found, `Email-Verifier` 0.5, the three enrichments 0.2 when
  found; its balance `Get-Account-Details`'s `requests.credits.available`. The CRMs that sign in
  through their MCP servers (Attio, Close, folk, Streak, Affinity; Day.ai lists a launch, below)
  list no credit actions or launches: their
  sheets name their free reads, so Compose reads them, and their never-lists name each one's
  documented deletes, merges, member, group, role and permission tools (Attio's `merge-records`,
  `update-list`, which changes who may see a list, and its workspace members and teams; Close's
  deletes, users, memberships, groups, roles and billing, and, as old Atlas left them out, its
  voice agent, call tasks, workflows and email drafts; folk's group members, roles and group
  visibility; Streak's `feedback`; Affinity's seven deletes, its merges, `get_users` and
  `send_feedback`); anything else they list is a change the user asks for. An
  answer that isn't JSON (Attio's TOON) comes back as its words, `{"text": …}`. The finders and
  research apps besides Hunter: Prospeo (an email 1 credit, a mobile 10, a search page 1, each
  only on a result; balance `get_account_info`'s `remaining_credits`), RocketReach (its searches
  free; a lookup 1 lookup credit; never `account`, whose answer holds the raw API key, so no
  balance read), Anymail Finder (a person 1, a decision maker 2, a company's emails 1, only on a
  verified email; a check 0.2; never `report_bad_email`; balance `credits_left`), Findymail
  (tool names guessed from its API, which publishes none: an email 1, a phone 10, a check 1;
  balance `get_credits`), TheirStack (a job 1 credit and a company 3 a result, searches capped at
  25 a call, a company's technologies or buying intents 3; creating, changing or switching on a
  webhook says its cost in words, since each record it sends is charged; never its
  subscription, invoices, team, API keys, list deletes, datasets or messages to its people;
  balance `get_billing_credit_balance`'s `api_credits`) and Store Leads (its 11 reads free, its
  plan paying for them). Copper (CRM, through its API) lists its catalogue's reads, its searches
  among them, as free, and never each record's delete, unrelating two records, its users
  (`listUsers`, `getUser`) or the account's custom field definitions and activity types (its
  admins' settings); anything else is a change the user asks for. Tomba (Find people, through its
  API): free its account, rate limits, domain status and suggestions, technologies, leads, lists
  and attributes, flags and bulk jobs' reads; free changes its leads, lists, attributes and bulk
  jobs (their credits are spent when results are first downloaded); never its API keys, the bulk
  webhook secret, its deletes, archiving or cancelling a bulk job, or flagging data (it reaches
  Tomba's people); credits, only on a result, a finder 1 search credit (6 with `enrich_mobile`), a
  domain search 1 for each 10 of `limit` (51 with phones, capped at 10 results), a verifier 1
  verification credit, a phone 5, a company search 1, similar companies 1 for each 10, person and
  company 1 and both 2, a phone check 1, an email count, format or location 1 email count credit,
  email sources and a bulk download in words. Its balance is its account read's allowance less
  what it says was used (`BalanceRead.used`), and an action spending another of its balances
  names its own read (`CreditAction.balance`: the verifier's verification credits, the counts'
  email count credits), which its card shows and `app_spends` reads before and after. Nutshell
  (CRM, through its API with a key and the user's login email) lists its catalogue's reads as
  free, and never its deletes (soft, kept 30 days, still never), its users, the account's custom
  fields or its invoices; anything else, JSON Patch updates among them, is a change the user asks
  for. Icypeas (Find people, through its API with a key): free reading searches, counting a
  search's matches and the user's subscription and credits (asked with their login email, so no
  balance read: its cards show none, as RocketReach's); credits an email search 1 and a domain
  search 1 when found, a check 0.1, a person or company from its database 0.02 each returned
  (`items` the dot path `pagination.size`, capped at 100 a call and set to 100 when left out:
  a call holds a page, which Icypeas makes 100 by default and up to 200), a reverse lookup 10, a
  profile 1.5, a company page 0.5, a profile URL 1, each only when found, and the bulk forms each
  of those for each item at most. Coresignal (Research, through its API with a key): free its
  searches (filters, Elasticsearch queries, meaning), which answer ids; credits, only on a 200, a
  company or person record 20 (fewer where an enrich names fewer bundles), headcount history 10,
  a job or post 1; a search preview 20 a page; its agentic search 20 fast, 100 reasoning. Its
  balance is the `x-credits-remaining` header its answers carry: no free read says it (a search
  may spend a credit itself), so a card shows what the last approved action's answer said, as of
  then, and none before the first or after one that said none; an approved action's outcome
  says the balance its answer gave and no credits spent. Built and switched off until each vendor
  permits apps like Atlas (`tests/api/test_ws_switched_off_mcp_apps.py` switches them on):
  Day.ai (CRM: its read-only tools free; `update_campaign_member`, `send_email` and
  `send_notification` free changes, run when the user asks; `draft_campaign_outreach` on
  `campaignId` a launch, its drafting of the whole campaign; never its workspace members and
  instruction, its assistant's settings and skills, its email sharing rules, Slack connection,
  email drafts, its folder tool, which deletes folders too, its campaigns' statuses and taking a
  person out of a campaign), Lusha (Find people: its filter values, account usage and tables' and
  jobs' listings free; creating and changing tables free changes; a contact 1 credit, 5 with
  `revealPhones`, a company 1, each charged at least 1; its prospecting searches' cost in words,
  as its docs say it two ways; never its table deletes and removals, plans and credit packs, CRM
  connection and exports, nor any webhook (`never_words`); balance `account_usage`'s
  `credits.remaining`), LeadMagic (Find people: its balance, usage, cost preview, catalogs and
  sheets' and bulk jobs' reads free; editing a sheet's rows and columns free changes; finders and
  checks from 0.25 to 10 credits, those charging a range or per result in words, its local-leads
  search "200 credits up front"; never deleting sheet rows or columns, archiving a sheet, a
  sheet's requests to other services and recipes setting them up, or old Atlas's cloud, CRM and
  sequencer pushes and imports; balance `check_credit_balance`'s `credits`; a run over 5 credits
  answers with LeadMagic's own confirmation first, which a second card approves), Dropcontact
  (Find people: tool names as old Atlas
  and a hosted copy of its server call them; an enrichment 1 only on a verified email, a check
  1; balance `check_credits`'s `credits_left`), Bouncer (Find people: its 9 tools; a check or a
  domain 1, a list in words; balance `check_credits`'s `credits`) and Explorium (Research: its
  statistics free; a fetch 1 credit a record, 2 with its intent filter, `page_size` and `size`
  capped at 100; a prospect's contact details 5; matching, events, autocomplete and company
  enrichments on a card with no figure), Smartlead (Outreach, through its API with a key:
  `tests/api/test_ws_smartlead.py`; its 65 reads free (campaigns, their steps and numbers, the
  account's analytics, leads and their threads, notes, tasks and tags, the Master Inbox, lead
  lists, mailboxes with their passwords and tokens withheld and their warm-up stats); launches
  `startCampaign` (start or resume), and, while the campaign is sending, `addLeadsToCampaign`
  (its `lead_list` counted), `resumeLead`, `resumePausedLead` and `pushLeadToSubsequence` (a
  subsequence's id); never its deletes and other HTTP DELETEs, adding mailboxes, warm-up switches
  (`never_words` "warmup" besides `updateWarmupSettings`, the unblock codes, bulk mailbox changes
  and suspending a mailbox); anything else, pausing and stopping a campaign, its settings,
  schedule and steps, replies and forwards among them, is a change the user asks for; no credits,
  its plan pays), FullEnrich (Find people, through its API
  with a key: `tests/api/test_ws_zerobounce_and_fullenrich.py`; free its credits and the results
  of an enrichment or reverse lookup it started, polled until FINISHED; an enrichment by what each
  of its `data` asks for in `enrich_fields`, a work email 1, a personal email 3, a mobile 10,
  spent as the job finds them, so its card's outcome may show less spent than it will; a reverse
  lookup 1 an email, a people or company search 0.25 a result (`limit` capped at 100 and set to
  100 when left out), a lookup 0.25, each only on a result; its key check never offered, by its
  name; balance `getAccountCredits`'s `balance`) and ZeroBounce (Find people, through its API with
  a key, the same tests; free its credits, the key's own API use and its allow and block rules; a
  check 1 and a batch check 1 an address of `email_batch`, none for an unknown result, an email
  find or domain search 20 when found, inbox activity 1 when found, an A.I. score 1; never its
  Warmup API, which sends email (`never_words` "warmup"); balance `getCredits`'s `Credits`).
  SignalHire, switched on since its written approval (2026-10-20), is on Find people, through its
  MCP server with a key (`tests/api/test_ws_signalhire.py`): its searches, profiles without
  contacts, finding a company, its two balances and filter values free (its searches spend a
  daily quota, no credits), `search_candidates_query`'s `size` capped at 25; a contact reveal 1
  contact credit for each of `items` matched, its balance `check_balance`'s `credits`, and a
  company's details 1 company credit, with no balance, as no tool says company credits; both use
  the durable receipt executor, which alone sets `spend_credits_confirmed`, after scoped
  authorization or the applicable Approve.
