# Linear and Figma connections

Connectors offers Linear under Code and Figma under Documents when the server holds each
OAuth application's client ID and secret. Both are on-demand connections usable in chat,
Compose and accepted routines. They do not mirror data into the Rolodex or LLM wiki.
The implementation scope and open provider gates are tracked in
[the spec](../../.scratch/linear-figma/spec.md) and its tickets.

Current action policy is `docs/specs/2026-10-15-requested-work-autonomy.md`: supported
requested Linear issue/project creation and reversible updates execute within checked scope.
Linear and Figma comments communicate to people and retain their exact action-specific card;
an explicit request to review an ordinary edit first also keeps review.

## OAuth setup

Register Atlas's own applications, with each exact engine return URL:
`<engine-origin>/oauth/callback`. Behind the gateway this is its HTTPS origin; local development
uses `http://127.0.0.1:8700/oauth/callback`. The desktop opens provider sign-in in the browser;
state is single-use and expires, with S256 PKCE. Credentials stay in the profile's protected
credential directory. Reconnect preserves the same provider identity; removal forgets local
credentials even if provider revocation cannot be reached.

Configure `LINEAR_OAUTH_CLIENT_ID`, `LINEAR_OAUTH_CLIENT_SECRET`,
`FIGMA_OAUTH_CLIENT_ID` and `FIGMA_OAUTH_CLIENT_SECRET` in the engine key file. On EC2 use
`set-key NAME`, entering each value privately; it restarts profiles. No keys are checked in.
Linear requests `read,write`, with the user as actor and no admin scope. It distinguishes the
organization/user pair and refreshes rotating tokens. Figma distinguishes users by string ID,
uses Basic client authentication, and refreshes through `/v1/oauth/refresh`.

Figma's default granular scopes cover current user, file content/metadata/versions,
comments read/write and published file library content. A private application and a publicly
approved application have separate release gates. Folder/file enumeration is unavailable to
public OAuth apps under Figma's current rules, so Atlas doesn't request `folders:read` or
claim discovery. Supply a known file link/key. See
[Figma folder access](https://developers.figma.com/docs/rest-api/folders-endpoints/).

## Operations and limits

Linear tools read issues by link/identifier, search titles/names and filter issues/projects,
list teams, members, states and labels, and read project/comment context. Follow returned
cursors for remaining candidates. Writes create/update issues and projects and add comments.
References must be accessible exact UUIDs in the selected connection; updates send only the
requested fields. Creation uses supported caller-generated UUIDs. A durable request ID retains
its payload and result across restart. Lost replies are reconciled by resource identity and
requested fields; ambiguous outcomes refuse another write. This is not a general GraphQL executor
or a provider-wide atomic-write guarantee.

Figma tools read a file/selected node with bounded depth (default 3, maximum 5), published
components/styles, comments and version history. Version pages return `more` and `next_cursor`;
follow that cursor only for the same file. Each page is limited to 50 versions. They export PNG/JPG/SVG/PDF or original image
fills found in the selected node. Downloads go over https on the default port only to Figma's
asset hosts its REST docs' examples name (`s3-alpha-sig.figma.com` and its S3 buckets, such as
`figma-alpha-api.s3.us-west-2.amazonaws.com` and `figma-downloads.s3.amazonaws.com`; no other
host, under figma.com or not), without authorization headers, cookies or redirects, and retain files with source provenance. Exports are limited to
20 MiB or the configured file limit, whichever is smaller. JSON replies are limited to 10 MiB.
Comments require an exact node plus offsets or a root comment in that file. An unconfirmed post
returns candidates and requires clarification; it never repeats automatically.

Native canvas edits, file creation, Variables API and MCP design context are unavailable here.
Atlas must obtain its own approved official MCP client access before implementing those tickets;
REST sign-in does not authorize native editing. Figma plan, seat, file permission and scope
restrictions still apply. Provider waits use the existing bounded, visible, cancellable boundary.
No destructive deletion is exposed.

## Linear event setup

The user accepts an event-only routine with an exact Linear connection ID and source
`linear.issue:<team-uuid>:update` (or sorted comma-separated create/update actions).
Instant Linear for every user needs no admin per user: the Linear app's own webhook serves every
workspace that installs it, and connecting Linear routes the user's organization to their profile,
which keeps only issues they are assigned, created or follow (`atlas/connections/instant_linear.py`,
`docs/adr/2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md`). A routine scoped to
one team can still use a team webhook:

It needs no scheduled time. A workspace admin creates a separate team-scoped Issue webhook
for this profile/organization binding, with a random 32-character lowercase hex callback route:
`https://<gateway-origin>/events/linear/<route>`. Do not reuse a webhook for unrelated work.

As the profile's Linux user, with its existing ATLAS_HOME, configure:

```sh
atlas linear-event --route <route> --connection <connection-id> \
  --routine <routine-id> --revision <accepted-revision> --team <team-uuid> --actions update
```

The CLI privately prompts for the webhook signing secret (at least 16 characters); stdin is
also supported. Optional `--project` and `--issue` narrow delivery by exact UUID. They do not
expand accepted authority. The binding lives in a mode-0600 profile credential file. As root,
register only routing metadata:

```sh
profilectl linear-event <profile-name> <route> <connection-id>
```

The gateway relays at most 256 KiB to that profile and overwrites its connection-routing header.
The profile verifies raw HMAC-SHA256, the signed timestamp within 60 seconds, organization and
team, then persists a receipt before returning 202. Delivery ID and signed-payload hash both
deduplicate. Recovery re-reads the current issue before admitting one accepted routine occurrence.
Failed reads retain receipts with a 60-second retry delay and show an interrupted-access notice.
Removal triggers are unavailable because deleted issues cannot be re-read; readiness refuses them.
Pausing, deleting, editing the accepted revision, removing the binding or removing the connection
prevents further execution. Reconfigure after accepting a new revision. Coverage begins after an
admin has tested delivery; there is no historical backfill or provider-gap detection guarantee.

To retire delivery, pause/remove the routine, remove its specific webhook in Linear, then run
`profilectl linear-event <profile-name> <route> <connection-id> --remove` and remove the profile's
`credentials/linear-event-<route>.json`. Removing the connection automatically deletes its
protected binding files; the upstream webhook and gateway route still need admin cleanup.
Never remove another routine's/shared subscription. Ordinary API requests still require bearer
authentication. [Routing decision](../adr/2026-10-11-linear-events-route-to-the-verifying-profile.md).

## Verification and release gates

Automated tests exercise public sign-in/chat/Compose calls, uncertain writes, token refresh,
retained export downloads, provider size limits, signed receipts, replay, paused/removed routines,
API restart, profile routing and provider migrations. Desktop tests cover Connect and capability
copy. `scripts/check` runs required local checks; Linux server conformance is a separate CI job.
Real OAuth application registration, public Figma review, real-account write/webhook acceptance,
installed Mac/Windows smoke checks and native MCP approval remain operational gates.

Linear's automatic binding covers the verified member's organization without a team selector;
its current issue read applies team restrictions only when the binding names one. On engine start,
a durable updated-at window catches up the member's assigned, created and followed issues, one
page at a time, through the ordinary receipt recovery and authorization path. A completed pass
rests until the next engine start. Current GraphQL reads cannot reconstruct deleted or inaccessible
issues after a missed webhook.

Authorized fresh Linear reads retain only a provider updated-at value with source route/revision,
grants and task id for startup deduplication. No issue body is retained there. A completed or
currently eligible task suppresses that exact version after temporary evidence expires; failed,
stopped or fenced work does not. A local catch-up receipt's startup generation remains stable
across pages/retries and changes on the next engine start.
