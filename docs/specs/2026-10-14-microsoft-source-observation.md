# Microsoft source observation

Protected Microsoft observers feed the ordinary Atlas event execution: persist a validated
change, retrieve actual current source context, then inspect related Open items and prepare
useful work. Questions and results use the existing card. Source content is evidence and grants
no authority. Sending a message alone neither finishes an outcome nor establishes a reply wait.

## Installed paths

Connecting Microsoft subscribes the user's mail, calendar, OneDrive, all pages of their Teams
chats and, where the company's admin consented to channel messages, the channels of their teams
(`atlas/connections/instant_microsoft.py`), and every start subscribes whatever is missing. Each
route is the profile's own and registered by the route broker before the subscription is made,
so Graph can validate the public URL; disconnecting deletes each subscription first.
Discovery and setup are independent per product and team: an unavailable OneDrive or Teams
permission never prevents Outlook subscriptions. Chat, team and channel listings follow every
continuation page; Graph or broker quota failures remain visible as incomplete setup.
Admin-consented `OnlineMeetingTranscript.Read.All` also installs the connected user's
`users/<id>/onlineMeetings/getAllTranscripts` subscription, with basic `created` notifications
and a two-day renewable lease. Only that user's transcript paths map to `/me` reads.
`atlas graph-event` still configures one resource by hand. clientState is generated privately;
it never enters arguments, model context or output. A changed protected binding requires a
greater revision.

For example, mail uses product `mail`, resource `me/messages`; calendar uses product `calendar`,
resource `me/events`; a selected OneDrive or SharePoint drive uses product `drive`, resource
`drives/<drive-id>/root`. The user's own OneDrive, which Atlas sets up (`Binding.own_drive`), is
subscribed at Graph as `me/drive/root`, the form personal and work accounts both take
(`drives/<id>/root` is work-only); its notices may name either form, and reads keep the drive's id.
A drive chosen by id here is subscribed, and its notices taken, by that id only. Pass the exact
HTTPS `--callback`, Profile `--connection`, random `--route`, and optional expected `--tenant`.
Actual resource visibility and existing product grants are checked before setup. Graph subscriptions
are created with immutable Outlook identity and basic notifications, followed by current reads.
Setup saves the protected binding before Graph's validation handshake and rolls back a failed
installation. Setup at a higher revision deletes the superseded subscription, best effort; one left
behind expires and the new binding refuses it.

An Outlook meeting wakes Atlas 15 minutes before it starts, as a Google one does: each event
Graph told Atlas of keeps its start (read in UTC), and as it comes near it is read again and,
still on, handed to Atlas as an approaching meeting (`atlas/api/graph_calendar_wakes.py`). A
moved meeting waits for its new time; a cancelled one never wakes.

`POST /events/graph/<route>` echoes an opaque validationToken as plain text. Notification bodies are
bounded to 256 KiB and typed; a batch may hold any number of notices, since Graph documents no limit
and retries a refused batch whole. Every batch member must match the protected subscription and
clientState, configured tenant when supplied, and exact selected resource. The actual subscribed
Graph user ID is mapped to the same account's `/me` reads. Graph's collection casing
(`Users/<id>/Messages/<id>`) is accepted while IDs stay exact; a `users/<id>@<tenant>` form must
name the notification's tenant and any stored tenant (`graph_event_bindings.canonical_resource`).
Data cannot choose another account, subscription or Profile. Rich encrypted resource notifications
are not accepted as an alternative source of authority. Durable identity handles provider replay;
actual current-state receipts also prevent duplicate work from reordered push or recovered changes.
Same-card continuations refresh the source again; failed/stopped work remains retryable.

Renewal runs before expiry; reauthorizationRequired uses reauthorize while renewal is not due, and
one PATCH combines reauthorization with imminent renewal. These requests are not issued in rapid
succession. subscriptionRemoved recreates the supported subscription, and missed delivery wakes
independent recovery. A lifecycle demand is kept apart from error text until maintenance succeeds
(`graph_lifecycle.py`). Local connection removal deletes protected bindings and fences old
callbacks. Provider subscriptions expire unless renewed; deployment operators should delete unneeded
upstream subscriptions as part of removal. No live subscription or tenant setting was changed by
local implementation.

## Actual scope and recovery limits

- Outlook push covers the selected mailbox messages. Incremental recovery owns independent deltas
  for all visible mailbox folders and their descendants, including custom folders and the user's
  independent sent mail. Junk, Deleted Items and Drafts (and their descendants) are excluded before
  reading message bodies or admitting investigation. It does not consume Rolodex's Inbox/Sent
  position. Expired markers use the configured bounded recovery window (seven days by default). Its
  cutoff, final marker and paging cursor persist until every page is observed, including across
  restart. A folder deleted during recovery is skipped without losing completed folders' positions;
  access refusals remain source-health failures. Push notices use metadata-only draft/folder checks
  before any body read, and ignored notices finish quietly without a model call. New folders are discovered on startup or a notice, with their messages recovered since
  the last successful pass. History outside that window remains a gap. A message whose id is an
  exact successful Atlas `email.send` receipt is Atlas's own write echo: push and recovery record
  its receipt (so a redelivery dedupes) without admitting an investigation, and the send receipt
  stays the progress evidence. This is never a blanket exclusion of messages authored by the user.
- Calendar push rereads the current event, preserving cancellation, attendee, occurrence,
  originalStart and iCalendar identity in the source context. Calendar-view delta windows cover
  seven days behind and thirty ahead and advance as time moves. A restarted window is a baseline
  that announces only events with a stored fingerprint. Atlas updates private goals and their
  scoped checks from current evidence; approaching a meeting uses scheduled continuation.
  Cancellation is not proof a meeting was held or an outcome was completed.
- Drive root push wakes the delta reader rather than turning drive metadata into a result card.
  Changed items use the existing file metadata/download/extraction readers. Moved, deleted,
  unreadable and truncated content remain explicit evidence states. Positions hold cursors and
  hashes rather than a whole drive mirror. An expired delta also rereads up to twenty previously
  observed exact references; unseen historical changes before a fresh cursor remain uncovered.
- Teams supports basic subscriptions plus bounded recovery for an explicitly selected `chats/<id>/messages` or
  `teams/<id>/channels/<id>/messages` resource under current delegated chat/channel grants.
  Actual changed messages and the visible bounded conversation are read before Open items.
  Selected Teams subscriptions use a two-day lease and lifecycle callbacks; `--checks-only`
  retains the scoped check path. Documented OData notification keys normalize only within the
  exact selected conversation. Identity-only notices retain durable resource generations because
  later edits may reuse the same body; fresh current-state receipts suppress unchanged retries.
  Each bounded pass retains its provider page cursor and item hashes through restart, rather than
  truncating the collection to the first twenty messages. Teams messages come newest first, so a
  selected conversation's first pass records a baseline and later passes stop at the first page
  holding a message already seen (`graph_scoped_recovery.py`). Tenant-wide, all-chat and encrypted
  rich-notification coverage is not claimed.
- External Microsoft transcript readiness is pushed for scheduled meetings organized by the
  connected user, when the admin has consented; current metadata and VTT content are read from
  the exact notice's path. Explicitly selected `me/onlineMeetings/<id>/transcripts` collections
  also support startup/notice-driven retained page recovery. A meeting
  ending does not invent a transcript. Delegated OnlineMeetingTranscript.Read.All and tenant
  policy/visibility are required; denied, unavailable and partial content remain explicit.
  Tenant-wide application subscriptions and private-channel unsupported cases are not advertised.
  The user-wide transcript enumeration API requires application permissions, so delegated
  startup recovery cannot enumerate unseen transcripts missed while offline; it never pretends
  to cover that gap. This limitation does not cause repeated polling.

`source.list` distinguishes protected setup awaiting its first successful check, selected-resource
monitoring, expiry/interruption and global pause. Monitoring means the described scope, not complete
coverage of Microsoft 365. Observation and execution recheck account grants, binding revision and
Task ownership around asynchronous provider reads. Questions retain the same card after access repair.

## Evidence and external acceptance

`tests/api/test_graph_events.py` drives the real HTTP callback, connection RPC, ordinary event
worker, scripted Atlas and card RPC. It covers current calendar context, clientState/subscription/
tenant/resource isolation, removal, independent user-sent immutable mail, Atlas send echoes on
push and recovery (`test_graph_mail_catchup.py`), Teams reply recovery, actual extracted drive
content, transcript VTT readiness, lifecycle reauthorization/renewal and reordered current-state
deduplication. Additional public tracers cover documented chat/channel
OData payloads, successive identity-only edits, expired multi-page mail recovery and restarting
selected Teams/transcript scans between pages; a Teams pass after the baseline stops at messages
already seen. Provider fixture VTT is actual text/vtt.

Live tenant consent, callback validation through the deployed gateway, real subscription renewal,
expired-history recovery and overnight source/card operation require the final environment
acceptance ticket. Local tests do not claim those live results.

## Verified provider references

- [Basic webhook validation and clientState](https://learn.microsoft.com/en-us/graph/change-notifications-delivery-webhooks)
- [Supported resource and subscription scopes](https://learn.microsoft.com/en-us/graph/api/resources/change-notifications-api-overview?view=graph-rest-1.0)
- [Outlook subscriptions](https://learn.microsoft.com/en-us/graph/outlook-change-notifications-overview)
- [Folder-specific message deltas](https://learn.microsoft.com/en-us/graph/delta-query-messages)
- [Drive delta identity and latest-token behavior](https://learn.microsoft.com/en-us/graph/api/driveitem-delta?view=graph-rest-1.0)
- [Transcript notification permissions and tenant policy](https://learn.microsoft.com/en-us/graph/teams-changenotifications-callrecording-and-calltranscript)

Initial Outlook meeting learning follows every calendar-view continuation page, keeping the
same frozen window and UTC preference, so meetings past the first hundred still wake before
start without an edit.
