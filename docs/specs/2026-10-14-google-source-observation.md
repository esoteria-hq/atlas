# Google source observation

Google source changes enter direct Atlas investigation after reading current permitted evidence.
No Jev, bulk-mail relevance classifier or callback preview decides whether Atlas may investigate.
Open items remains the private unfinished-outcome document; only useful results, required inputs
and blockers produce cards. Connection assessment and ordinary chat remain separate.

## Protected resource selection

Each Profile has private `credentials/google-event-<route>.json` bindings, written through
`atlas.integrations.google_event_bindings.save`. Select the connection ID from `connection.list`,
a random 32-character hexadecimal route, one product, one to 64 exact resource identities and a
positive revision. Changing selection requires a new revision. Removed accounts/grants/bindings
fence collection and current-source execution before and after asynchronous reads. Disconnect
removes bindings and protected channel tokens; provider sign-out revokes the account token.

A selected binding enables observation, not broader access or new external-action permission.
Source snapshots and supporting text are untrusted evidence. Private channel tokens and Pub/Sub
credentials never enter model context, Open items, cards or ordinary API responses.

Bindings are written when the user connects Google, and again at every start for whatever is
missing (`atlas/connections/instant_sources.py`, `instant_google.py`): Gmail behind the server's
shared door, the calendars the user owns, and their whole Drive (`WHOLE_DRIVE`), each Calendar and
Drive binding at a route of the profile's own that the route broker registers
(`docs/adr/2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md`). No operator
writes a binding or registers a route. Disconnecting stops Gmail's watch and each channel at
Google before the sign-out. Profile authentication has only an exact POST exception for
`/events/google/<route>`; bearer exemption is followed by provider-specific verification,
current account/grant validation and resource selection.

## Gmail

Use product `gmail`, the exact connected lowercase mailbox address as its sole resource, and
supply `callback_url`, `topic="projects/PROJECT/topics/TOPIC"` and
`service_account="ACCOUNT@PROJECT.iam.gserviceaccount.com"`. The topic's project must match the
Google OAuth application's project; Google's watch API enforces this. Enable Gmail and Pub/Sub
APIs, create the topic, grant Gmail's `gmail-api-push@system.gserviceaccount.com` publisher access,
and create an authenticated Pub/Sub push subscription using the exact callback audience and
configured service account. Required IAM roles and JWT token-creator permissions are configured
at Google, not inferred from a connected mailbox.

The engine registers a Gmail watch that leaves out spam, the bin and promotions, and renews it
daily or before expiry. It verifies
Google certificate signatures, token lifetime, issuer, exact audience, verified email and exact
service-account identity, allowing 30 seconds of clock skew so a token Google's clock issued
just ahead of the server's is still current. The notice's mailbox must match the protected
connection; its `historyId` arrives as a JSON number, and fields Google adds are ignored. Durable
callback delivery IDs prevent replay from creating new work; a wake generation survives callback
arrival during a source read. Notifications wake the existing proactive mail history cursor,
which is independent of Rolodex acknowledgement and refreshes actual conversations again before
Atlas executes. Expired history uses the existing bounded catch-up window. Incoming and independent
sent mail remain observable; exact successful Atlas send receipts annotate echoes without
suppressing the user's own sends. Sending does not by itself create an expected reply or close an
outcome.

## Calendar

Use product `calendar` and exact permitted calendar IDs, including `primary`. With a public
callback, per-calendar channels are registered and replaced before expiry. Once the replacement
is installed the old channel is stopped through `channels/stop` (best effort) and forgotten, for
Calendar and Drive alike (`google_observers._watch_channel`); each private token is bound to the
connection, selection revision and provider resource ID. A forged token, wrong resource ID,
obsolete binding or removed account cannot wake another source. Any resource state of an
authentic channel wakes a fresh read: Google's docs name more states than their tables list
(Drive's example sends `changed`).

Incremental sync tokens and page positions belong to the proactive consumer. The initial and
expired-token recovery window covers seven days back and 90 days ahead, in bounded pages of 100;
recurring instances are expanded with their provider occurrence identity. The window is renewed
before its horizon runs out. Moves, cancellations and attendee answers are current evidence,
never proof the meeting happened. Current source refresh runs again after queue delay or a card
answer. Per-event timers wake preparation 15 minutes before the current start even if no calendar
modification occurs; timing changes/cancellations are rechecked before action. Atlas coordinates
existing preparation and pending outcomes rather than counting an invite as a completed meeting.

## Drive

The automatic whole-Drive binding covers exact file selectors in change routines. A notice's
changed file is reread under that binding; it need not equal the whole-Drive resource marker.
The change feed and its watch include the user's shared drives (`supportsAllDrives`,
`includeItemsFromAllDrives`); a shared drive's own change names no file and is skipped. Since
2026-12-04 Atlas holds `drive.file`, so Google reports changes only to the files Atlas made; the
user's other files never reach the feed, and nothing about them fails
(`docs/adr/2026-12-04-google-drive-is-the-files-atlas-makes-and-atlas-leaves-google-chat.md`). An
account connected earlier with all of Drive keeps reporting every file until it reconnects.

Use product `drive` and exact selected file IDs. Changes-page tokens and watch channels are
independent of other consumers. A page may identify other files, but only selected IDs are read
and admitted. Each selected source loads actual current metadata and text through existing
Drive extraction, including Docs, Sheets and Slides (a Doc, Sheet or Slides file Drive no longer
shows Atlas is read through its own app; another such file reads as absent). Unreadable formats
retain metadata and an
explicit incomplete read. Truncated exports remain incomplete. Deleted/inaccessible files do not
prove that an obligation was fulfilled. An expired changes cursor seeds a new marker and rereads
only selected files; unchanged current-state fingerprints do not repeat work. File metadata and
version fingerprints are retained, not a Drive replica or permanent document-content mirror.

## Chat and Meet

Retired 2026-10-17: Google Chat and Meet don't tell Atlas of changes, and Atlas checks no app on a
timer but a quiet Gmail or Calendar (Quiet spells, below), so nothing observes them. Atlas reads
them while it works.

## Quiet spells

Google's notices can be late or lost. A Gmail or Calendar reader with a push binding that has had
no notice and no good read for 15 minutes is read anyway, as a notice would wake it. One with no
good read for an hour is unread until a read succeeds again, or until Atlas isn't meant to read it.
Atlas logs one ERROR per account and product as that begins, counts the product once for the
server's `sources-unread` alarm, and shows the product Interrupted, which makes
the connection's Stuck card at once (`api/quiet_sources.py`,
`docs/adr/2026-11-25-a-quiet-google-account-is-read-anyway.md`).

## Health and acceptance

`source.list` distinguishes an installed verified watch/check, needs-setup, interruption and
paused observation. Chat/Meet without selected bindings explicitly report required setup.
Provider failures retain scoped retry eligibility and do not disable another selected source.
Connection bootstrap and incremental mail reads recheck the current account and grants before
every provider request, including retries after backoff. Queued mail investigations also retain
their Task ownership fence; removing access during a wait prevents another provider read and
cannot create a stale repair question.
Native setup still requires external acceptance against a deployed Google OAuth application and
real public gateway: Google IAM/publisher access, authenticated Pub/Sub delivery, Calendar/Drive
channel replacement, quota behavior and permission removal must be exercised there. Scripted
provider HTTP and normal engine/card tests verify software behavior, not live provider credentials.

Focused acceptance: `tests/api/test_google_events.py` covers current Calendar/Drive/Chat/Meet
source-to-card paths, Chat and Meet baselines at selection, unselected file isolation, genuine
signed Gmail Pub/Sub and watch renewal, Calendar channel authentication/deduplication/removal,
approaching meetings and expired sync recovery. `tests/integrations/test_google_observation.py` verifies the watch HTTP contract.
Full shared checks and batch review remain the parent implementation's gate.

References: [Gmail push](https://developers.google.com/workspace/gmail/api/guides/push),
[Pub/Sub authentication](https://cloud.google.com/pubsub/docs/authenticate-push-subscriptions),
[Calendar sync](https://developers.google.com/workspace/calendar/api/guides/sync),
[Calendar push](https://developers.google.com/workspace/calendar/api/guides/push),
[Drive changes](https://developers.google.com/workspace/drive/api/guides/manage-changes),
[Drive push](https://developers.google.com/workspace/drive/api/guides/push),
[Chat messages](https://developers.google.com/workspace/chat/api/reference/rest/v1/spaces.messages/list),
[Workspace Events](https://developers.google.com/workspace/events/guides/events-chat),
[Meet transcripts](https://developers.google.com/workspace/meet/api/reference/rest/v2/conferenceRecords.transcripts/get).
