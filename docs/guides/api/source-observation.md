# Source observation and recovery

How Atlas hears of a change in the user's apps and catches up: the source families, `source.list` and its health, Stuck cards and lost access, source capability declarations, promise observation, connection assessment, signed Slack callbacks, `InstantSources`, declared resources, source recovery, and first discovery. Moved from `atlas/api/AGENTS.md`.

Current behaviour: `docs/specs/2026-10-15-atlas-event-workflows.md`,
`docs/specs/2026-10-15-proactive-coverage-and-acceptance.md` and each family's
`*-source-observation.md` spec. Source modules here come in families, one per provider or kind
(`google_`, `graph_`, `slack_`, `linear_`, `custom_webhook_`, `business_`, `declared_`, `device_`,
`promise_`): `*_events.py` turns a verified callback into a durable delivery receipt with no
model work on ingress;
`*_observers.py` keep that family's own incremental positions; `*_current.py` and
`*_event_context.py` reread the actual current source at execution, before Open items, each
`*_event_context.read` only reading: it returns `fresh_reads.Fresh` or raises an outcome
(`Gone`, `Settled`, `Unreadable`, `Transient`), never fencing, finishing or making a card stuck.
`fresh_reads.prepare` is the one policy for what a read's outcome does: work the run lost is
left alone, proactivity off makes it ready, lost admission fences it, a failed read records the
source problem where its health is proven (Slack only), retries quietly or makes the card stuck,
every read under its family's time limit
(`docs/adr/2026-11-05-one-policy-decides-every-fresh-read.md`). A new source family names a
`fresh_reads.Reader` in `event_context._BY_SOURCE` and writes only its read; and
`*_source_health.py` say what `source.list` reports, each as one `source_health.Health`. Authority (`source_authority.py`) is checked
at collection, admission, execution and again after every await: `source_authority.guarded`
reaches the connection with that check run before every provider request and hands it back
for the reads between. What an observation was admitted under (binding route and revision,
account grants, a promise's per-account source grants) is read through
`observations.admission_of`, never as raw context keys; `source_authority.admitted` rechecks it. A new wire shape goes in
`contracts/` (`sources.py`, `*_events.py`, `*_watches.py`, `webhooks.py`).

Connection bootstrap, incremental mail and Linear receipt recovery/current-context refresh use
the same per-request fence, including provider retries after backoff. Revoked reads cannot send
another request or create a stale repair question. Accepted explicit Linear routines retain their
authority when ambient proactivity is switched off. Chat pagination persists the provider cursor
with its original creation-time lower bound until the final page; equal timestamps cannot lose a
later page (`test_google_event_recovery`, `test_source_observers`, `test_linear_event_dispatch`).

Card input and source observation: `message_file.start` can bind an upload to a waiting card
Task and its current `AskUserQuestion` question ID. A run that prepared an approval card and then asked
waits `answer` (its question card), not `approval`; the answer preserves independent waiting drafts. Explicit Stop, dismissal or a newly
prepared replacement withdraws them; unchanged task/source authority is still required at Send. `task.answer` retains finished, owned `file_ids`;
stale questions and other Tasks are refused. `task.questions` returns finished,
exact-current-question uploads for recovery on another Device or after restart; incomplete
uploads are omitted. These input files remain readable only in the same card family/discussion.
`source.list` reports health per connection and product: bounded Gmail/Outlook mail checks,
Google push and native channels (`google_source_health.py`), Graph basic subscriptions and
selected checks (`graph_source_health.py`), Slack, Linear, business, declared and Device watches;
a product with nothing installed reports needs setup, on demand or unavailable. Gmail and Outlook
are monitoring only while their app's notices say so, never for having been read: with nothing
set up to tell Atlas (a run on the user's own computer) Gmail, Calendar, Drive and each Microsoft
product are on demand, saying Atlas looks at them only while it works (`not_set_up`), never that
Atlas sets it up, and a failed Gmail read is interrupted. No line promises a round reads them: rounds go over only apps that tell Atlas of no
change (`round_messages`). Connectors shows
each reason to the user as it is, so Google's and Microsoft's say in plain words how soon Atlas
hears of a change, or what stopped and what Atlas does meanwhile (`source_health.py`): a failed
read leads with "Atlas couldn't reach <product>:" before the provider's own words
(`couldnt_reach`), Microsoft's removal or re-sign-in notice reads as Microsoft having stopped
telling Atlas (`stopped`), never its event's name, and a read stopped because what Atlas may read
changed says so (`ACCESS_CHANGED`, what Google's and Microsoft's reads stop with). Each collector
(`source_observers._COLLECTORS`) runs as its own step with its own timeout; its failure is kept
and backed off under `collector:<name>` (`source_positions.collector_key`) and shown in that
product's health without stopping the others. Slack channel failures are kept per channel and
named in health; a Gmail watch past its expiry, and a Slack workspace neither delivered nor
checked for three check intervals, read Interrupted. Each connection Atlas can't use is one Stuck
card (`stuck_connections.py`, keyed in `store/watched_stuck_cards.py` so losing it again makes no second
card): lost access (`needs_reconnect`) at once, a product that stays Interrupted, or reads Needs
setup after Atlas had observed it, after 15 minutes of the engine running (a restart counts them
again, since the collectors retry only while it runs). Its task waits `connect`, notifies once and
never runs a model (Try again re-checks, running failed source checks now); it settles out of
sight once the connection is well. Event work fenced only because its connection needs
reconnecting is held (`store/lost_access.py`, wait `lost-access`, no notice) instead of stopped,
and is ready again once the user connects the account. A change not yet admitted waits the same
way, whether its account stopped before admission took it up or while the Decision model read it:
for a reconnect, for proactivity or for its app to be switched on again. Only a removed connection
or changed permissions drop it (`source_authority.waits_for`). A routine's run, timed or not, that
can't go on until the user reconnects an account is held as event work is (`lost_access.wait_for`,
kept in `reconnect_waits`): before it starts, its event's account; part way, the Connect fix it
published through `PublishResultCard`, for the accounts of that connector needing reconnecting that
its tool calls reached (every one when it reached none). Its card stays quiet, with no stuck reason
and no notice: the connection's card is the one notice for every run waiting on it, and a later run of
the same routine joins the wait (`scheduler.enqueue`'s "running"). The recovery loop
(`lost_access.resume`) makes it ready once every account it waits on is connected, a run that had
started told "I connected HubSpot: carry on.", and stops it once one is removed. A connection's first review is remembered by provider account identity and
grants (`store/source_reviews.py`), so adding a removed account again only catches up mail since
its coverage. Atlas's own sent mail (a successful `email.send` receipt's message id) is not a new
mail event: bounded mail checks skip it, and Graph push and Graph mail recovery record its receipt
already handled (`graph_current.atlas_send`), so it dedupes without an investigation. Production
`create_app(observe_sources=True)` starts connection assessment and source observation; tests opt
in explicitly. Registering the production push endpoints (Pub/Sub topic, Graph callback, Slack
app) is operator setup, listed under "External acceptance prerequisites" in the coverage spec.

Source authority is rechecked after asynchronous mail refresh as well as at collection/admission.
Snapshot expiry preserves immutable conversation/grant references for pending card continuations.
Proactive discussion Task inspection suppresses raw progress through the owning execution card;
the requested answer remains in that card's discussion. An inherited check deadline pauses the
pending Open item without claiming fulfilment.

Source capability declarations include per-product event families, existing read interfaces,
permissions, setup prerequisites, documented/unverified/on-demand status and known gaps.
GetConnectorStatus reads the same Profile-local metadata as source.list through the shared engine
port, with optional provider filtering, plus each connector's custom instructions
(`customInstructions`); declarations grant no runtime authority. Device source
health distinguishes enabled/online scoped access from offline or switched-off connectors.
Linear monitoring requires a current accepted binding and read grant, not merely past receipts.
`/events/linear/<route>` answers every signed delivery 200, used or not (another team's issue,
a comment): Linear counts any other answer as a failure and disables a webhook that keeps failing.

Ambient Linear issue dispatch rereads current issues again at execution, after queue delay or
card continuation. Current grants, protected binding revision and team/project/issue identity are
checked around the read. Global proactivity pause retains receipts and ready admitted Tasks for
resume: ambient receipts stay retained but outside the due page (`store/linear_events.pending`),
and ready event Tasks don't count toward the task queue (`store/tasks.queued_count`). A receipt
that finds no queue room retries with backoff up to 2 minutes (`linear_events.defer`). Source
revocation stops investigation. Execution snapshots use the shared bounded evidence
format. The direct ingress/socket behavior is covered by test_linear_events and
test_linear_event_dispatch.

Promise observation (`store/promise_observations.py`, `api/promise_observers.py`) reads no
provider: a promise's context is its `owes` item, its person and its source note, read off the
pages again before queued Atlas execution (`api/promise_context.refresh`; a promise changed or
gone since is out of date). Proactive Atlas fetches the email or meeting the note names itself,
under its own source authority. Only a promise whose page's last touch or due date falls within
30 days is followed, so the first fill's years of history start nothing. Ready meeting context
also reloads retained evidence at execution.

Meeting promise investigations expose current recording state and corrected current_transcript
separately from the write-up edition's retained transcript and validated quotes. Pending or
unavailable current transcription is explicit and cannot establish completion. Rewrites retain
legacy promise identity and archived outcome resolution; due checks communicate genuine blockers
and useful prepared results through their owning card.

Connection assessment shares bounded grant-fenced mail preview reads between collection and
dispatch, with fresh execution context, eight recent conversations and explicit incomplete
history. Relevant older evidence remains available through authorized readers. Its purpose line
asks for what needs the user now in the new account's recent activity: mainly that account, the
user's other apps only to understand what it found there, recent and still-live work only, each
real unfinished thing added to Open items once, and to finish once it knows what needs the user.
It runs with the `connection_assessment` toolset (a Mac's `device.ready` too): never asking, so
what blocks it stays an Open item for a later check. Successful empty assessments stay
private: connection status or limited history alone does not justify a card. The assessment's
purpose stays provider-neutral; useful source-backed work, something the user must decide or do,
and concrete access failures remain eligible for cards, with relevant coverage limits only when
they change what the user should do. API-key and OAuth connections use the same durable
account/grant checkpoint. With `observe_sources=True`,
the authenticated Device listener emits an initial assessment for a new connector scope,
independently of the Rolodex's readings; an unchanged hello does not repeat it. Device scope revisions
fence pending old investigations, and offline unadmitted observations remain for reconnect.
See `docs/adr/2026-10-14-connection-assessment-is-independent-of-monitoring.md`. Initial
availability is not advertised as a live file, message or note monitoring subscription.

Signed Slack callbacks use protected current workspace/channel bindings and the app-wide verified
gateway route. Bindings are keyed per route and connection (`<route>-<connection id>`,
`atlas.integrations.slack_events.binding_key`); the gateway's `x-atlas-slack-connection` header
picks one. An event counts as the binding's when its conversation is listed or Slack's
`authorizations` name the binding's workspace and member (`Binding.user_id`), and its workspace is
`team_id` or an authorized one (a Slack Connect channel names the other company's); an authorized
conversation the list lacks, such as a first DM, is added to the binding as saved at that moment
(`slack_events.keep_channel`); the list itself follows Slack's membership events, and a refresh
keeps the same member's DMs already held (a binding names its member from its next refresh, which
every engine start runs, without a new revision). Slack names one installation per event, so of two
Atlas users in a new DM only the named one hears it until the other's list catches up.
`/events/slack/<route>` is an exact POST-only bearer exception; a random route without the provider
signature cannot admit model work. Current visible thread context is fetched off ingress and again
after waits, with authority checked around each request. Edits and signed deletions change evidence;
absence never fulfils a goal. Bounded channel/history and known-thread comparisons retain
independent positions; unchanged snapshots do not wake Atlas. Exact successful send receipts
annotate known echoes without dropping independent user work. source.list reports configured scope
and missing history honestly, and removal fences old callbacks. See
`docs/adr/2026-10-14-slack-events-share-one-signed-app-callback.md` and infra/server/README.md for
app registration, dedicated gateway signing configuration and external acceptance still needed.

Apps tell Atlas of a change; nothing is set up by hand. `create_app(observe_sources=True)` builds
`InstantSources` (`atlas/connections/instant_sources.py`): `SignIns` hands each finished sign-in's
connection id to it, `source_observers.watch` sets every connection up once at start, Slack's
membership events (`slack_events.add_routes(on_membership=)`) list the user's conversations again.
A membership refresh for the same workspace and signing secret keeps its binding revision;
accepted changes in a still-visible conversation survive, while leaving that conversation fences
its pending work. Explicit binding revisions still fence older observations.
`remove_connection(before_sign_out=)` stops each app's notices while the sign-in still works.
Each provider's piece (`instant_google`, `instant_microsoft`, `instant_slack`, `instant_linear`,
`instant_github`) asks the route broker over its socket (`atlas/integrations/route_broker.py`); without one (tests,
a Mac) nothing is set up. A failed setup is kept at `instant:<provider>` and source.list shows it
as needs-setup. At start `source_catch_up` wakes all installed sources once. Slack's
`slack_startup` scans durable channel/thread pages against fingerprints; Linear's `linear_startup`
resumes a frozen updated-at window through local receipts and the normal recovery path. Continuations
and failed reads keep their positions; a completed pass rests until the next start, never on a timer,
but for a Gmail or Calendar reader with a push binding. One with no notice and no good read for
15 minutes is woken anyway, and one with no good read for an hour is unread
(`quiet_sources.py`, `store/unread_sources.py`). A product with a reader unread (an account's
calendars are one) logs one ERROR as that begins, is counted once for the `sources-unread` alarm
(`proactive/run_metrics.py`) and reads Interrupted, so its connection's Stuck card comes at once,
until a read succeeds. A reader no longer read (a calendar dropped, a binding removed), an account
Atlas isn't meant to read (needs reconnecting, switched off, reading not allowed) and every account
while proactivity is off have none unread; the card's Try again reads every unread reader now
(`docs/adr/2026-11-25-a-quiet-google-account-is-read-anyway.md`). Mail with no push set up (Gmail
with no binding, Outlook with no mail subscription: every mailbox of a Self-hosted Atlas) rests
`quiet_sources.READ_UNTOLD_MAIL_EVERY` (three minutes) after a read instead of until woken
(`quiet_sources.mail_rests_until`,
`docs/adr/2026-11-30-mail-nothing-tells-atlas-about-is-read-every-few-minutes.md`).
Source health includes failed startup reads. Live Slack reads retain exact message fingerprints
through `slack_conversations.read(on_message=)`; messages omitted from a partial page stay unseen
for catch-up, regardless of when that page was read. Retention and access loss still limit
reconstruction. Slack startup transition identities include the durable scan id, so a state
that later returns is a new occurrence. A Slack event is always kept, and starts no Wake-up of
its own when a startup pass's change to its conversation started a Wake-up after the event
happened that didn't fail or stop (`slack_startup.covered`): Slack retrying a delivery that
failed during a restart wakes Atlas once. Linear's `linear_read_versions` retains only the provider
updated-at value, source revision/grants and task id after an authorized fresh read. Exact-version
deduplication survives temporary-context expiry and checks that the task is still eligible;
failed/stopped/fenced work and changed source scope do not hide a new investigation.

`source_observers` integrates native Google/Graph, business/declared resource and Device adapters;
each maintains independent durable positions and current scope fences. `event_context` refreshes
actual current source evidence before related private Open items, then names any open outcome
the user paused or stopped that cites the same exact source (`open_items.paused_sharing`, at most
five), so Atlas records new evidence on it without restarting it; `open_items.add(atlas_started)`
still refuses a parallel active entry. Watched research keeps the
existing observed/handled snapshots, quota and owning routine/card, with no second monitor.

Declared exact free resource reads and owned Link/campaign/async-job/research lifecycle
observations follow `docs/specs/2026-10-14-declared-source-observation.md`. Discovery proves a
current read schema and exact resource; it does not grant a whole-account stream or a new paid
monitor. Originating successful job/campaign receipts and exact account/host checks preserve
existing authorization. Device source setup, eligibility, current native reads and successful
write receipts follow `docs/specs/2026-10-15-device-source-observation.md`; offline, revoked,
excluded-folder and changed-vault scope cannot become fresh evidence.

PR #66 source recovery: Graph mail uses `graph_mail_folders` for independent per-folder delta
positions, excluding Junk/Deleted/Drafts before reading bodies. Every message a mail reader
leaves out on purpose is kept as Passed over with why (`store.passed_over`: Promotions, spam,
the bin, junk, a draft, an Echo, a shared drive's own change, a disarmed webhook's delivery, a
first read, an email the mail check couldn't record: set aside once, logged with its id, so one
email never stops the rest), in the transaction that moves the reader past it, for `atlas trace why`
(`trace_why.py`) and `atlas trace proactive` (`trace_proactive.py`). Every receiver keeps a
Rejected notice before it refuses (`notice_refusals.refuser`, `store.notices`, 7 days, never
content; Linear's unused signed deliveries still answer 200). A Gmail push Atlas couldn't check,
because it couldn't download Google's signing certificates, is no Rejected notice: it is logged on
its own and answered 503, so Pub/Sub delivers it again, and while a download fails the
certificates kept from the last one check notices for up to a day (`google_push_auth`). A reader that can't read a span of
changes keeps a Gap (`store.gaps`): Drive's expired token reads what was modified since, Graph's
lost sync and lapsed transcript notices say what wasn't read. Google Calendar and Drive pages too
long for one pass keep their place (`<key>:resume`) and resume; a notice channel Google refuses,
and a failing Outlook meeting wake, wait their back-off. Each Round slot that doesn't run keeps
why (`round_slots`: skipped, or missed while Atlas was down), and an Open item check keeps why it
couldn't start and the work that set it going. Microsoft product discovery is
isolated and paginated; consented user-organized transcript push validates the connected user
before current VTT reads. Delegated Graph cannot enumerate unseen historical transcripts.
Signed Linear `OAuthApp/revoked` callbacks mark the connection as needing reconnect and remove
local bindings/tokens, fencing previously admitted source work.

## First-discovery delivery

`create_app(discover_mail=True, observe_sources=True)` enables first-time mail discovery; the production CLI enables both, and API tests opt into the discovery collaborator explicitly. `first_discovery.initialize` excludes preexisting connected profiles the first time discovery runs (`enabled_at`), so a restart before a new profile's mail enrolls never excludes it; the migration conservatively retains prior connection/review history. Usable mail access enrolls once, preserving the original connection time; each mailbox reads the fixed 30 days before its own access became usable (`window_before`), so one added later is read where its recent mail is. A conversation that stays unreadable, or whose evidence keeps failing at publication, is left out after three attempts and reported as unavailable. Ordinary assessments for excluded profiles remain active.

`first_discovery` keeps bounded private batches as `connection.discovery` observations, on the existing Agent/task recovery path. `event_context` refreshes actual batch conversations before Open items. A source timeout is isolated so another mailbox can produce value; interruption, queue saturation, grant changes and reconnect preserve coverage and publication identity. Publication uses normal owning cards with existing action authority. An Open item first discovery keeps gets its check like any other (`docs/adr/2026-11-11-every-open-item-gets-its-check.md`).

`discovery.status` returns eligibility/progress, coverage, account-specific incomplete reasons, source-backed published findings, original access time and target time. It is separate from `source.list`. `discovery.seen` idempotently records an actual Home viewport observation using the server clock; querying/listing never implies seeing. Neither call grants source access or action permission.

## Lost-connection need words

A connection-origin Connect card for an account needing reconnecting uses the engine's Reconnect
sentence. `connection_holds` counts undismissed failed cards and unique still-held lost-access
runs for the exact connection id and compatible provider, without counting pending drafts.
The API supplies uncut action phrases to the pure `store.stuck_needs.need`; a never-connected
work card keeps its existing Connect behavior. The policy and publication tradeoffs are
recorded in `docs/adr/2026-11-14-needs-you-words-follow-current-cards.md`.
