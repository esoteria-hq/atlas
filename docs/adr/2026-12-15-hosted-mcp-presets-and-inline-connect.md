# Vetted hosted MCP presets and opt-in finance connectors start switched on

Vetted entries in `atlas/hosted_mcp_catalog.json` and the remaining four opt-in finance
connectors (`stripe`, `link`, `quickbooks`, and `ramp`) in `atlas/native_connectors.py` now start
switched on (`"starts_on": true` and `finance_switch=True`). Users on hosted Atlas see 205
ready-to-connect catalog presets out of the box alongside all ten native and managed finance
providers, while ToS-blocked, admin-callback-only, and broken entries stay switched off and every
admin override remains in force.

## Decision

### Hosted MCP catalog (`atlas/hosted_mcp_catalog.json`)

All 214 presets (covering 204 unique `service_id` entries) were audited across their reference
guides (`skills/using-hosted-mcp-*/references/*.md`), upstream plugin manifests and READMEs,
vendor terms where flagged, and live unauthenticated `GET`, `POST initialize`, RFC 9728 protected
resource, and RFC 8414 authorization server discovery checks.

- **205 of 214 presets (198 unique `service_id` entries) are switched on** (`"starts_on": true`):
  `granola` was already on (`docs/adr/2026-11-09-granola-starts-on.md`), and 204 vetted presets
  were flipped on (`4` anonymous, `6` bearer, `194` oauth, giving `195` enabled oauth presets in
  total).
- **Flagged clean preset enabled (`contracko`):** Contracko (`https://app.contracko.com/mcp`)
  advertises RFC 7591 dynamic client registration, client metadata document support, public
  client auth (`none`), and PKCE S256, and its upstream README invites AI clients with one-click
  OAuth under Common Paper CSA v2.1 terms with no pre-registration gate or AI training restriction.
- **9 presets (8 unique `service_id` entries) remain switched off** (`starts_on` omitted,
  defaulting to `False`):
  - `gong` (`https://mcp.gong.io/mcp`): Stays off per `docs/adr/2026-11-09-granola-starts-on.md`.
    Upstream config uses static client credentials, requires a Gong tech admin to register the
    app callback, omits `none` from token auth methods, and carries developer terms barring
    competing products.
  - `mintlify-cursor-plugin--mintlify-admin` (`https://mcp.mintlify.com`): Mintlify allows
    pre-approved clients (Claude, ChatGPT, Cursor, Devin) without configuration, while hosted web
    clients must have their redirect domain explicitly added by a Mintlify dashboard admin under
    MCP Settings.
  - `workable` (`https://mcp.workable.com/mcp`): Upstream README notes that Workable validates
    `redirect_uri` against a pre-approved list and returns `redirect_uri_mismatch` unless
    Workable Support allowlists the client's callback URI.
  - `greenhouse` (`https://mcp.us.greenhouse.io/mcp`): Upstream README and Greenhouse docs require
    a customer Site Admin to enable scopes under Dev Center MCP Access and register the client
    redirect URL under the Clients tab before sign-in works.
  - `clerk` (`https://mcp.clerk.dev/mcp`): Both the MCP endpoint and
    `/.well-known/oauth-authorization-server` return HTTP 530 (Cloudflare origin error; Clerk
    moved its hosted endpoint to `mcp.clerk.com`).
  - `tierzero` (`https://api.tierzero.ai/mcp`): Host fails DNS resolution (`ConnectError`).
  - `launchdarkly--launchdarkly-ai-configs` (`https://mcp.launchdarkly.com/mcp/aiconfigs`): Returns
    HTTP 404 on both `GET` and `POST initialize`, with no route-specific resource metadata (while
    `launchdarkly--launchdarkly-feature-management` responds cleanly and is enabled).
  - `infobip-mcp--infobip-message` (`https://mcp.infobip.com/message`) and
    `infobip-mcp--infobip-observe` (`https://mcp.infobip.com/observe`): Both advertise
    `https://auth.infobip.com/realms/infobip`, whose RFC 8414
    `/.well-known/oauth-authorization-server/realms/infobip` URL returns HTTP 403 Forbidden (the
    two anonymous search and deep-research Infobip presets initialize cleanly and are enabled).

### Native finance connectors (`atlas/native_connectors.py`)

`stripe`, `link`, `quickbooks`, and `ramp` are flipped from `finance_switch=False` to
`finance_switch=True`, joining `xero`, `brex`, `mercury`, `expensify`, `navan`, and `zoho_books`
(`atlas/apps_books.py`). All four continue to respect `finance.providers.<id>: false` in
`config.yaml` via `config.FINANCE_SWITCHES` and `config.finance_switched_on`. Proactive Round
isolation (`docs/adr/2026-11-18-the-round-never-reads-money-apps.md`) is unchanged: the Round never
reads money apps regardless of switch state.

### Unchanged ToS-blocked apps (`atlas/apps_*.py`)

All 13 native and managed apps carrying `switched_off` in `atlas/apps_*.py` (`dayai`, `affinity`,
`activecampaign`, `intercom`, `lusha`, `leadmagic`, `dropcontact`, `bouncer`, `fullenrich`,
`zerobounce`, `explorium`, `smartlead`, and `fireflies`) stay untouched and switched off.

## Admin disable overrides

`atlas/hosted_mcp_catalog.py` checks `not listed("disabled")` whenever `preset.starts_on` is true.
An operator who puts `hosted_mcp: disabled: [<preset_id>]` in the profile's `config.yaml` hides
the preset from `mcp.catalog` and ask-to-connect search, blocks normalized `mcp.start`,
`mcp.refresh`, and token refresh against it, and hides any already connected entry from
`SearchAppActions` and `RunAppAction` (`docs/specs/2026-10-26-hosted-mcp-catalog.md`). Likewise,
`finance.providers.<id>: false` switches any default-on finance connector back off and blocks
custom MCP enrollment of its address.

## Consequences

- Hosted deployments offer 205 catalog presets plus all vetted native finance connectors without
  per-profile `enabled:` lists in `config.yaml`.
- Because `starts_on: true` evaluates `disabled:` rather than `enabled:`, configuration and tests
  that previously tried to hide a preset by writing `hosted_mcp: enabled: []` must use
  `hosted_mcp: disabled: [<id>]` instead.
- Follow-up audits when onboarding new presets or re-enabling held ones (`clerk`, `tierzero`,
  `launchdarkly--launchdarkly-ai-configs`, `infobip-mcp--infobip-message`,
  `infobip-mcp--infobip-observe`, or admin-allowlist vendors) should confirm RFC 7591 registration
  or client metadata document support plus public reachability before flipping `starts_on`.
