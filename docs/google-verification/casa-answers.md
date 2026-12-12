# CASA answers for the Atlas Mac app

Answers and evidence for the CASA assessment at assurance level AL1 (a verified self-assessment):
the lab reads our written answers, code and scan output against each test case of the App Defense
Alliance's CASA testing guide; it doesn't test the app itself. One section per requirement, 1.1 to
6.7. Each says whether it applies, the answer to give the lab, the evidence, and the status.

Status words:

- **Meets**: true of the release built from `main` once the branches [README.md](README.md) lists
  are merged. Send this file only after those merges.
- **Honest No**: Atlas doesn't do what the test case asks; the answer gives the compensating
  controls.
- **N/A**: the test case describes something Atlas doesn't have.
- **Evidence owed**: the answer is ready, but the lab also wants an artifact nobody has produced
  yet.

Evidence is named by file and function rather than line, so it survives edits, and the scan and
probe output by what it is. The code was read on 2026-12-08, on `main` at 15281cd52 and on the
branches README.md lists. The evidence pack (the scan reports, the secret scan, the advisory check
and the probes) was made the same day from those branches' heads.

## Scope

Give the lab this sentence for what is assessed:

> This assessment covers the Atlas Mac app and the Atlas engine it installs on the user's own Mac,
> which together use Esoteria's Google OAuth desktop client. That client sits in a Google Cloud
> project of its own, which holds nothing else. Esoteria's hosted Atlas service is a separate
> deployment, with its own project, that this app does not use, and is out of scope.

What that leaves out of the evidence: `atlas/gateway`, `atlas/machines`, `infra/`, cloud computers
on EC2, and shares and admin links served through the gateway.

For 1.1, 1.2, 1.3, 2.2.2 and 3.3:

> The Atlas Mac app has no user accounts, passwords, verification codes or administrative
> interface. It serves the one macOS user who installed it, on that Mac.

For 2.3.1, 2.3.2 and 2.3.4:

> The desktop app authenticates each request with a bearer token in the `Authorization` header, or
> the WebSocket subprotocol for sockets, and issues no JWTs. For optional local browser access to
> the self-hosted Web UI (`/sign-in` and `/app`), the engine sets one `atlas_token` cookie with
> `HttpOnly`, `SameSite=Strict`, `Path=/`, and `Secure` whenever served over HTTPS, and enforces
> same-origin `Origin`/`Referer` checks on every cookie-authenticated WebSocket and mutating
> request (`atlas/bearer.py`, `atlas/api/self_hosted_web.py`).

## 1 Authentication

### 1.1 Strong passwords (1.1.1 to 1.1.3): N/A

> The Atlas Mac app has no user accounts or passwords. It talks only to an engine on the same Mac,
> run by the same macOS user. The engine accepts a 256-bit random token created on that Mac at setup
> and stored only as a SHA-256 hash. No external user authentication service is used. Google and
> other sign-ins in the app grant Atlas access to the user's data through OAuth; they don't log the
> user in to Atlas.

Evidence: `_setup()` in `atlas/cli.py` (`secrets.token_urlsafe(32)`, `auth.save_token`);
`atlas/bearer.py` (hash and compare).

### 1.2 Default accounts (1.2.1): N/A

> No accounts exist, and nothing is publicly exposed: the engine listens on 127.0.0.1 by default.

Evidence: `serve` arguments in `atlas/cli.py` (`--host` default `127.0.0.1`);
`scripts/install-unix/services.sh`.

### 1.3 Out-of-band verifiers (1.3.1 to 1.3.4): N/A

> Atlas sends no SMS or email codes. Where a connector signs in with a device code (GitHub), the
> code is the vendor's, made and checked by the vendor.

Evidence: device flow in `atlas/api/sign_ins.py`.

## 2 Session management

### 2.1 No secrets in URLs (2.1.1, DAST): Meets

> The engine reads its token only from the `Authorization: Bearer` header or the
> `atlas-bearer.<token>` WebSocket subprotocol, never from a URL. The app sends it the same two
> ways. Two URLs carry one-time values by design: the OAuth return carries the provider's one-time
> authorization code, as OAuth requires (and the engine's access log is off for that reason), and
> the cloud computer's screen stream carries a single-use, short-lived ticket for that stream; the
> session token rides in the subprotocol beside it.

Evidence: `atlas/bearer.py`; `desktop/src/shared/engine-client.ts`,
`desktop/src/shared/client-version.ts`; `atlas/api/screen_ws.py`; access log off in `atlas/cli.py`
(`serve`). The authenticated scans (see "The scans") found no secret in a URL. Their one
informational note of this kind names the debug report's `session` parameter, which is the id of
the chat to include in the report, not a credential (`atlas/api/debug_reports.py`).

### 2.2 Session invalidation (2.2.1 to 2.2.3)

**2.2.1 Logout: Meets.**

> The Mac app shows Sign out of Atlas in Settings › Account. Before anything ends, its confirm says
> that every window signed in with this key stops at once (this one and any on other computers
> connected to this Atlas), what the app deletes on this Mac (see 6.6), and how to come back. On
> Sign out the engine deletes the token's hash and closes every socket that token opened (WebSocket
> code 1008); every later request with it is refused with 401. The app then deletes its token files
> and clears what it kept on the Mac.

Evidence: `add_sign_out_route()` and the token check in `atlas/api/auth.py`; `answerSignOut()` in
`desktop/src/main/sign-in.ts`; `SignOut()` and `selfHostedSignOutWords()` in
`desktop/src/renderer/app/settings/AccountTab.tsx`;
`docs/adr/2026-12-07-ending-the-engines-token-closes-the-sockets-it-opened.md`, with its
2026-12-08 section on the Mac app's Sign out.

**Signing out of another computer's Atlas.** While the app uses an Atlas engine on another computer
of the user's, it also holds a copy of the key to the engine on this Mac (`client-here.json`), so
the user can switch back. That key belongs to the engine on this Mac and every device it set up, so
Sign out deletes this app's copy from disk and doesn't end it. The answer, if the lab asks:

> The key for the engine on this Mac belongs to that engine and the devices it set up; signing out
> of another computer's Atlas removes this app's copy of it from disk.

**Signing back in: Honest No, with the reason.**

> After Sign out, the signed-out screen offers Sign in on this Mac. It runs that engine's own
> `atlas setup`, the same command the installer ran at the first launch, which makes a new key,
> keeps its hash and writes the app's token file. It needs only the logged-in macOS user, the same
> trust as the first setup: the key is made by the user's own account writing files only it can
> write. No engine route makes a key, so no web page and no other computer can ask for one. The app
> makes a key only while the engine refuses the app's key and keeps no key's hash, as after a Sign
> out, so it never replaces a key another computer still uses.

Evidence: `desktop/src/main/self-hosting/sign-in-here.ts`; `SignedOut()` in
`desktop/src/renderer/app/access/SignedOut.tsx`; the same ADR's 2026-12-08 section.

**Expiry: Honest No, with the reason.**

> The engine's token is a stateful, server-side-revocable credential: the engine keeps only its
> SHA-256 hash and compares in constant time. It is created when the user sets up Atlas on their Mac
> and ends at Sign out, which deletes the hash and closes open connections. It doesn't expire on a
> timer, because the engine acts for the user in the background (scheduled routines, new email) and
> the app reconnects to it after sleep and restarts. In the default setup it never leaves the Mac,
> and it is stored readable only by the user's macOS account.

2.2.3 (stateless tokens) doesn't apply: the token is stateful.

**Connections at Sign out.** Sign out doesn't disconnect Google or other apps, by design: the
connections belong to the user's Atlas, not to the app's session, and the confirm says they stay.
Removing a connection revokes it at the provider first (Google's revoke endpoint), then deletes its
tokens. Evidence: `remove_connection()` in `atlas/api/connections.py`; `revoke` in
`atlas/integrations/google.py`.

**2.2.2 Password change: N/A.** Atlas has no passwords. Changing the Google password makes Google
revoke Gmail-scoped refresh tokens itself (Google's behaviour).

### 2.3 Session tokens (2.3.1 to 2.3.4)

- **2.3.1, 2.3.2 Cookie flags: Meets.** The desktop app uses no cookies. For optional local
  browser access (`atlas/api/self_hosted_web.py`), `POST /sign-in` sets `atlas_token` with
  `HttpOnly`, `SameSite=Strict`, `Path=/`, and `Secure=True` whenever reached over HTTPS
  (`_is_https()`). Over local `http://127.0.0.1` loopback, `Secure` is omitted so the local browser
  accepts the cookie on loopback. Failed `POST /sign-in` attempts are throttled per client address
  (10 failures per 60 seconds → HTTP 429 with `Retry-After`). Custom MCP clients are built without
  cookies (`atlas/integrations/providers.py`, `custom_http`).
- **2.3.3 Session tokens, not static keys: Meets, with the 2.2 answer.** The token is minted fresh at
  each setup (`secrets.token_urlsafe(32)`) and ends at Sign out. It is long-lived; see 2.2.
- **2.3.4 JWT: N/A.** The engine issues no JWTs. It verifies Google's push JWTs on the hosted
  service only (`atlas/integrations/google_push_auth.py`); the Mac app doesn't use push.

### 2.4 Sensitive account changes (2.4.1): Meets

> Every action, including Forget everything, connecting or disconnecting an account and changing
> the AI key, needs the full session token: all of them go through the token-checked WebSocket or
> HTTP routes. Payments additionally need a signature from a Secure Enclave key that only Touch ID
> unlocks, shown the amount.

Evidence: the middleware in `atlas/api/app_routes.py` and `atlas/api/auth.py`;
`desktop/src/main/passkey.ts`.

## 3 Access control

### 3.1 Access control (3.1.1 to 3.1.6): Meets

**3.1.1 to 3.1.3:**

> The engine serves one user: the macOS user who installed it. One middleware in front of every
> HTTP route and WebSocket refuses any request without that user's token with 401, before any
> handler runs. The exceptions are the requests a browser or a provider makes without the token,
> and each is authorised by its own secret: an OAuth state the engine minted, a random admin
> approval link, a provider's HMAC signature on a random route, or a coding job's own token. A
> share link opens nothing on the Mac app's engine. There are no roles: the token holder owns all
> data in the profile. Access control fails closed: a missing token file refuses every request,
> and any other read error stops the engine.

Evidence:

- The middleware: `atlas/api/app_routes.py`, `atlas/api/auth.py`.
- The unauthenticated pass in the evidence pack: every HTTP route answers 401 without the token
  (including `/health`, `/client/compatibility`, `POST /client/crashes`,
  `POST /client/debug-report`, `PUT /recordings/{id}/audio`, `POST /account/sign-out`,
  `/canvases/{file_id}`, `/docs`, `/redoc`, `/openapi.json`, and probes of `/static/`, `/assets/`,
  `/.git/`), and every WebSocket (`/ws`, `/voice/dictate`, `/voice/compose`, `/device`, `/screen`,
  `/mac-route`) refuses no token and a wrong one. The only routes that answer without the token are
  the designed open routes below, each with its own check.
- The designed open routes: `GET /` and `GET /oauth/callback` (state check in
  `atlas/sign_in_return.py`, `atlas/api/sign_ins.py`; `GET /` redirects to `/app` when no OAuth
  params are present and a self-hosted web bundle is installed); `GET /sign-in`, `POST /sign-in`
  (throttled token sign-in page) and `GET /app` (redirects unauthenticated browsers to `/sign-in`)
  in `atlas/api/self_hosted_web.py`; `GET /connect/{token}` (`atlas/api/admin_links.py`, hashed, 7
  days); `GET /shared/{link}` (`atlas/api/shares.py`, which opens no share on a self-hosted
  engine); `POST /events/{provider}/{route}` (random route from `atlas/source_event_route.py`, and
  each provider's signature checked with `hmac.compare_digest` in `atlas/api/*_events.py` and
  `atlas/api/messaging_callbacks.py`); `POST /model-relay/...` (`atlas/api/model_relay.py`).

**3.1.2:** a self-hosted engine, which the Mac app's is, makes no share links and opens no share,
so the viewer header that only Esoteria's hosted gateway sets is never read there. Share links are
256-bit random besides. Evidence: `_public_address()` and the share route in
`atlas/api/shares.py`; `tests/api/test_self_hosted_shares.py`.

**3.1.4 IDOR:**

> Each engine holds one user's data. Every path parameter is a server-issued UUID or opaque id,
> looked up in that user's own database; no parameter can name another user's data, because none
> exists in the engine.

Evidence: `atlas/api/recordings.py` (typed `UUID`), `atlas/store/message_files.py`,
`atlas/store/published_files.py` (uuid4 names).

**3.1.5 CSRF:**

> Desktop requests carry the bearer token in a header or WebSocket subprotocol that a cross-site
> page cannot set or read. Optional browser Web UI sessions use an `HttpOnly`, `SameSite=Strict`
> cookie (`atlas_token`), and `atlas/bearer.py` (`is_same_origin`) additionally enforces an exact
> same-origin `Origin` header on every cookie-authenticated WebSocket and a matching `Origin` or
> `Referer` on every mutating HTTP request. The token-free routes each check their own one-time
> secret. Every HTTP answer carries `Cross-Origin-Resource-Policy: same-origin`, so no other site
> can load it.

Evidence: `atlas/bearer.py`; `atlas/api/answer_headers.py`; `atlas/api/self_hosted_web.py`;
`tests/api/test_self_hosted_web.py`.

**3.1.6 Directory listing:** no directory listing exists in the engine. `/static/`, `/assets/` and
`/.git/` answer 401; `/web/{asset_path:path}` requires authentication (`RequireProfileToken`), serves
only individual files resolved strictly inside the built web bundle root, and refuses `..` or
symlink escapes (`atlas/api/self_hosted_web.py`).

### 3.2 OAuth (3.2.1, 3.2.2): Meets

> Atlas uses the OAuth 2.0 authorization code flow with PKCE (S256) for every provider that supports
> it, Google included; no implicit or password grant exists. Each sign-in gets a fresh 256-bit random
> state, persisted by the engine, accepted once, and expired after 1 hour. The redirect URI is fixed
> by the engine for each provider (for Google's desktop client, the RFC 8252 loopback address of
> the engine on the user's Mac, `http://127.0.0.1:<port>`) and is never taken from a request. The
> return page shows fixed text and never redirects onward. The app opens provider sign-in pages
> only from an allow-list.

Evidence: `pkce()` and `consent_url()` in `atlas/integrations/oauth.py` (verifier
`secrets.token_urlsafe(64)`, `code_challenge_method` S256, `response_type` code); `mint_state()`
and `loopback_return()` in `atlas/sign_in_return.py` (`v1.<profile>.<token_hex(32)>`); single use
and 3600-second expiry in `atlas/api/sign_ins.py` (`atlas/store/sign_in_flows.py`); the Google
connector's `Loopback("127.0.0.1")` in `atlas/native_connectors.py`; the page's headers
(`default-src 'none'`, its one style allowed by hash, `no-store`) in `atlas/sign_in_return.py`; the
allow-list in `desktop/src/main/sign-in.ts`.

`CHECK:` Slack's sign-in returns through a page on esoteria.ai (`atlas/native_connectors.py`). It
must redirect only to `http://127.0.0.1:<port>/`. Not Google, but a lab reading 3.2.2 may ask.

### 3.3 Admin MFA (3.3.1): N/A

> The Atlas Mac app exposes no administrative interface. The engine listens only on the Mac's
> loopback address and serves one user.

## 4 Communications

### 4.1 Cryptography and TLS (4.1.1 to 4.1.4)

**4.1.1, 4.1.2 TLS: Honest No for the engine's own port.**

> The Atlas engine runs on the user's own Mac, and the app connects to it at 127.0.0.1; this
> traffic never leaves the machine, so there is no public endpoint to scan with SSL Labs. An
> optional installer setting, off by default and never turned on by the Mac app, lets a user run
> the engine on another computer they own and reach it from the app; the documentation directs
> users to their home network or Tailscale, whose WireGuard tunnel encrypts the traffic. Every
> connection Atlas makes to Google and other providers uses TLS 1.2 or later with certificate
> validation through the operating system's and Python's default trust stores; no code turns
> certificate checks off.

Evidence: `serve` default host in `atlas/cli.py`; `--listen` in `scripts/install-unix/services.sh`
and `docs/self-hosting.md`; the connect code in `desktop/src/main/where-atlas-runs.ts`; no
`verify=False`, `CERT_NONE` or `check_hostname=False` in the engine (grep).

The compensating control in one line: TLS for `--listen` is not provided; the user's own network or
Tailscale encrypts it.

If the lab won't accept that, the options, cheapest first:

1. Accept only Tailscale (100.64.0.0/10) and loopback addresses for `--listen` (about 4 hours).
2. Serve TLS on `--listen` with a self-signed certificate whose fingerprint rides in the connect code,
   pinned by the app (1.5 to 2 days).
3. Tell the lab `--listen` is outside the assessed configuration: it is an installer option for
   Linux boxes and home servers, not part of the Mac app.

**4.1.3 Cryptography inventory: Meets.**

> - Sign-in tokens, AI keys and Vault entries: AES-256-GCM, a fresh 96-bit nonce from
>   `secrets.token_bytes(12)` per write, the file's path bound in as associated data.
> - The key: a 32-byte Vault key from the user's macOS login Keychain, put in the engine's
>   environment when it starts; the credentials key is derived from it with HKDF-SHA256. The engine
>   refuses to start without it. The key isn't rotated.
> - The engine token: SHA-256 hash at rest, compared with `hmac.compare_digest`.
> - Webhook signatures: HMAC-SHA256, and HMAC-SHA1 only where Twilio's scheme requires it.
> - Random values: Python's `secrets` wherever a secret is made.

Evidence: `atlas/integrations/tokens.py` (`AESGCM`, `HKDF`, `token_bytes`); the Keychain read in
`scripts/install-unix/services.sh`; `atlas/bearer.py`; `atlas/integrations/twilio_messaging.py`.

**4.1.4 Fail securely: Meets.**

> Every decryption failure (bad encoding, wrong tag, bad value) returns nothing and shows the same
> fixed message, so failures can't be told apart; the detail goes only to the log. GCM has no
> padding, so there is no padding oracle.

Evidence: the unseal path in `atlas/integrations/tokens.py`.

**Mail at rest: Honest No (Google's questionnaire asks, not a CASA test case).**

> User data stays on the user's own Mac, in a database readable only by their macOS account. Atlas
> doesn't encrypt the database itself; it relies on FileVault full-disk encryption for data at rest.
> Credentials are additionally sealed with AES-256-GCM under a key kept in the login Keychain.

Evidence: `atlas/store/db.py` (plain SQLite); the profile folder mode 0700 and the engine's umask
077 (`scripts/install-unix/services.sh`, `scripts/install-unix/profile.sh`).

## 5 Data validation

### 5.1 Input validation (5.1.1 to 5.1.10): Meets

Most of these are DAST cases: the authenticated scans are the evidence (see "The scans"). What the
code shows:

- **5.1.1 parameter pollution, 5.1.6 XML:** untrusted XML goes through `defusedxml`; ruff bans the
  standard parsers (`pyproject.toml`, banned-api list). A request refused for its shape is answered
  422 with where and why, never with the value sent, so nothing submitted is reflected
  (`atlas/api/refused_input.py`).
- **5.1.2 open redirect:** the engine never redirects to a URL from a request. The app opens only
  `https:` and `mailto:` links outside, denies new windows and blocks navigation
  (`desktop/src/main/links.ts`, `desktop/src/main/window-guards.ts`).
- **5.1.3 dynamic code: Meets, with the one dynamic path explained.** No `eval`, `exec`, `pickle`,
  `marshal` or unsafe YAML in the engine (bandit found none). Answer for the one dynamic path:

  > Model-written browser scripts are the one dynamic code path. They run in a separate Node.js
  > process with the permission model on, file and network access limited to an allow-list, and
  > code generation from strings turned off, inside a `vm` context, and they reach the page only
  > through an allow-listed bridge. Atlas's own fixed helper snippets are the only code passed to
  > `new Function`.

  Evidence: `cloud_computer/cloud_computer/browser_run_code.py`, `cloud_computer/run_code/worker.mjs`.
- **5.1.4 templates:** no template engine.
- **5.1.5 SSRF:** see below.
- **5.1.7 XSS:** see below.
- **5.1.8 SQL:** every value is bound with `?`. SQL text is built only from code constants: lists of
  placeholders, quoted state names from code, a choice between two code strings, column lists from
  code. The written answer to bandit's 517 SQL-string warnings is the decision record "SQL text is
  built from code and every value is bound" (2026-12-08, in `docs/adr/`), checked site by site;
  give the lab that file.
- **5.1.9 OS commands:** no `shell=True`, `os.system` or `os.popen`; every subprocess takes an
  argument list.
- **5.1.10 file inclusion:** file names are uuid4 or checked patterns; file reads on the Mac go
  through a resolver that checks the real path against the folders the user switched on
  (`atlas/api/engine_file_reach.py`).

**5.1.5 SSRF.**

> Every URL that comes from a user, the model, an email or a web page is fetched through a guard
> that allows only https to public addresses: it refuses localhost, single-label names and any
> address that isn't global unicast, resolves the name and refuses if any answer isn't public, then
> connects to exactly the address it checked, so DNS rebinding can't swap it; redirects are checked
> hop by hop. Pictures inside an email are fetched the same way. An IPv4 address wrapped in IPv6
> (mapped, compatible, or local-use NAT64) is refused; well-known NAT64 (`64:ff9b::/96`), which an
> IPv6-only network's DNS64 answers for an IPv4-only site, is judged by the IPv4 address it
> carries, so it reaches a public site and never a private one. Atlas's own browser runs behind a
> proxy that applies the same rule to every request, loopback included, and the app's own guard
> judges alike. Web search with a key goes through the search provider's servers, so nothing on
> the Mac connects to the URL.

Evidence: `is_public()` in `atlas/integrations/public_address.py`,
`atlas/integrations/public_network.py` (`PublicOnly`, `PublicTransport`);
`picture_transport()` in `atlas/approvals/email_original.py`;
`cloud_computer/cloud_computer/public_address.py`, `cloud_computer/cloud_computer/browser_proxy.py`;
`desktop/src/main/mac-route/public-address.ts`; the three guards' shared cases in
`cloud_computer/tests/public_addresses.json`, which include NAT64 of a public address (taken) and
NAT64 of loopback, private and link-local addresses (refused). The SSRF probe in the evidence pack
refused 127.0.0.1, localhost, plain http, 169.254.169.254, `[::1]`, `[::ffff:127.0.0.1]`, decimal
and hex encodings of 127.0.0.1, 10.0.0.1, `[fd00::1]`, names answering private or loopback
addresses, a name with one public and one loopback answer, and a public name redirecting to a
private one; the picture probe showed an email picture fetched from the address its name was
checked at, with nothing reaching 127.0.0.1.

The scanner's SSRF candidates, each answered:

1. `atlas/integrations/google_documents.py`: false positive; fixed host, the id percent-encoded.
2. `atlas/integrations/graph_pages.py`: false positive; next links must start with Microsoft Graph's
   own address.
3. `atlas/integrations/mcp_sign_in.py`: a real fetch of a URL the user typed, guarded by
   `PublicOnly` for custom servers; fixed vendors use their own fixed domain by design.
4. `atlas/integrations/zoho_books_wire.py`: false positive; base from a fixed table, path matched
   against a strict pattern.
5. `desktop/src/main/coding-jobs/opencode-install.ts`, `desktop/src/main/device/index.ts`,
   `desktop/src/main/self-hosting/plan-installs.ts`: false positives; pinned URLs with checked
   hashes.
6. `desktop/src/main/sign-in-relay.ts`, `desktop/src/main/sign-in.ts`: intentional; forwards a
   sign-in return only for a state the app opened in the last 10 minutes, only to its own engine,
   checking the Host header against loopback.
7. `desktop/src/main/where-atlas-runs.ts`: intentional; the user pastes a code naming their own
   engine, and the app asks only `/health` and `/client/compatibility` there.

**5.1.7 XSS.**

> The app's window runs only its own bundled code (`default-src 'self'; script-src 'self'`).
> Markdown renders without raw HTML, and the one `dangerouslySetInnerHTML` is fed only bundled SVG
> paths. Email HTML, pages Atlas made and app views render in sandboxed frames with no
> `allow-same-origin` and `default-src 'none'`. Every HTTP answer of the engine carries
> `X-Content-Type-Options: nosniff`, `Cross-Origin-Resource-Policy: same-origin` and a
> `Permissions-Policy` that turns off camera, microphone and every other device feature, and
> states its true content type. The engine's own pages (the sign-in return, self-hosted `/sign-in`,
> the share and admin link pages) run no script and allow only their own style, by its SHA-256 hash;
> none allows `'unsafe-inline'`. The self-hosted `/app` page runs only `'self'` scripts with
> `frame-ancestors 'none'` and `Referrer-Policy: same-origin`. A Canvas page, which draws a chart
> or view the model wrote, runs only its own
> two scripts and the style its runtime adds, by a nonce made for each answer, loads nothing from
> any origin, is sandboxed to scripts alone with an opaque origin, may be framed only by the
> engine's own pages, and is isolated from other sites' windows and resources
> (`Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`). A
> refused input is never echoed.

Evidence: `desktop/src/renderer/index.html`; `desktop/src/renderer/components/markdown.tsx`
(`skipHtml`); `desktop/src/renderer/components/icon.tsx`; `desktop/src/main/sealed-pages.ts`;
`atlas/api/answer_headers.py`; `LOCKED_DOWN_PAGE_HEADERS` and `style_source()` in
`atlas/sign_in_return.py`; `atlas/api/shares.py`; `drawn()` in `atlas/api/canvas_pages.py`;
`atlas/api/refused_input.py`; `tests/api/test_response_headers.py`. The scans' informational
"user-controllable attribute" note is the Canvas page's `theme` parameter, which the page reduces
to `light` or `dark` before writing it.

**The Mac app's Canvas frame: Honest answer.**

> In the Mac app, a Canvas and a web page Atlas made are shown in a frame the app serves itself, on
> its private `atlas-page:` scheme, from memory in its own process. That frame's policy allows
> inline script and style (`'unsafe-inline'`), because the page is the Canvas itself. No network
> address reaches it: nothing outside the app can load or frame it. It loads nothing from any
> origin (`default-src 'none'`), and it is sandboxed without `allow-same-origin`, so it can't read
> the app's storage or call the app.

Evidence: `POLICY` and `SealedPages` in `desktop/src/main/sealed-pages.ts`; the scheme's handler
in `desktop/src/main/index.ts`;
`docs/adr/2026-10-12-web-page-previews-run-sealed.md`.

**WebRTC in a Canvas: Honest answer.** Both Canvas policies carry the CSP Level 3 draft directive
`webrtc 'block'`, but it doesn't block WebRTC in Atlas:

> Chromium, which the Mac app's Electron is built on, doesn't know the `webrtc` directive. It logs
> it as unrecognized and ignores it, and applies the rest of the policy unchanged; we measured a
> page under the policy still gathering WebRTC candidates. What keeps a Canvas from WebRTC is the
> Canvas compiler: the engine compiles every Canvas on the server and refuses one that names
> `RTCPeerConnection`, `webkitRTCPeerConnection` or `RTCDataChannel`, or any other way out of its
> page (`fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `sendBeacon`, `importScripts`,
> `Worker`, `SharedWorker`, `serviceWorker`, `WebTransport`, `location`) or of making code from
> text (`eval`, `Function`), whether by name or through `window`, `globalThis`, `self`,
> `navigator`, `document`, `top`, `parent` or `frames`, and it refuses using a global object as a
> value or indexing it by a computed name. The directive stays in the policy so that a browser that
> enforces it blocks WebRTC too.

Evidence: `OUTSIDE`, `GLOBALS` and `GLOBAL_OBJECTS` in `desktop/canvas/compile.mjs`, which the
engine runs (`atlas/integrations/canvas_compiler.py`); the WebRTC probe in the evidence pack
(Chromium logs "Unrecognized Content-Security-Policy directive 'webrtc'" and still gathers
candidates).

If the lab wants a block at run time as well: remove `RTCPeerConnection` and its kin from the
frame's window before the Canvas module runs (`desktop/src/canvas/runtime.tsx`), and set Electron's
WebRTC IP handling policy to `disable_non_proxied_udp` (about half a day, with tests).

### 5.2 Untrusted files (5.2.1): Meets

> Uploads are limited to an allow-list of endings and media types. Every file is parsed in a
> separate process with limits on input size, expansion, members, entries, output, memory and time.
> Nothing uploaded is executed. HTML a user uploads or Atlas makes is shown only in the sandboxed
> frames described under 5.1.7, and downloads are served as attachments with `nosniff` and a strict
> CSP.

Evidence: `atlas/store/message_files.py`, `atlas/file_kinds.py`, `atlas/file_limits.py`,
`atlas/integrations/file_parse.py`, `atlas/integrations/document_worker.py`, `atlas/api/shares.py`.

## 6 Configuration

### 6.1 Dependencies (6.1.1): Meets

> Every package Atlas ships (the engine's, the browser service's and its npm tools, the app's
> runtime dependencies and Electron) is looked up in the OSV database. A change to any dependency
> file fails CI when one of them has an advisory that GitHub's advisory database rates high or
> critical, a CVSS v3 or v4 base score of 7.0 or more, or a malicious-package record. A daily run on
> `main` looks every package up again, so an advisory published after a release is seen the day it
> appears, and opens an issue. The attached output is from the release we submit: 0 high or
> critical advisories in 639 shipped packages.

Evidence: `scripts/check_advisories.py` and `scripts/cvss_scores.py`, run by `scripts/check` and
daily by `.github/workflows/advisories.yml`; the advisory check's output in the evidence pack. The
upgrades it called for (pypdf 6.21.4, aiohttp 3.14.5, certifi, pyasn1, soupsieve, Electron 44.12.1,
and the app's build tools) are in `uv.lock`, `cloud_computer/uv.lock` and `desktop/bun.lock`.

`CHECK:` re-run `python3 scripts/check_advisories.py --always` on the release commit and attach
that output, since the count above is from the branch heads.

### 6.2 Debug modes (6.2.1): Meets

> The engine runs with FastAPI's debug mode off; no handler returns a stack trace, and unexpected
> errors return a fixed message. It serves no API documentation pages or schema: `/docs`, `/redoc`
> and `/openapi.json` answer 401 without the token and 404 with it. Release builds of the app
> refuse a debugging port or pipe and set Electron's fuses; DevTools open only in development or
> when the user creates a `developer` file in the app's data folder.

Evidence: `_app()` in `atlas/api/app.py` (`docs_url`, `redoc_url` and `openapi_url` off),
`atlas/api/ws.py`; `desktop/src/main/release-debugging.ts`, `desktop/src/main/developer.ts`.

### 6.3 Origin header (6.3.1): Meets

> The engine has no CORS middleware and never emits `Access-Control-Allow-Origin`, so browsers
> refuse cross-origin reads. For optional cookie-authenticated Web UI requests, `atlas/bearer.py`
> (`is_same_origin`) verifies that `Origin` (and `Referer` on mutating HTTP requests when `Origin`
> is absent) strictly matches the server's own origin; cross-origin WebSockets and mutations are
> refused with 401.

Evidence: `is_same_origin()` in `atlas/bearer.py`; `tests/api/test_self_hosted_web.py`.

### 6.4 Subdomain takeover (6.4.1): Evidence owed

Applies to the Esoteria hosts the Mac app depends on: the update feed (`CHECK:` its host, the
`ATLAS_DESKTOP_UPDATE_URL` repository variable; downloads.esoteria.ai for the Linux installer),
esoteria.ai (privacy policy, Slack's sign-in bounce) and atlas.esoteria.ai (the app's default
server address, `desktop/src/main/connection.ts`).

> Updates are signature-checked before they install, which limits the damage of a takeover of the
> feed host.

Evidence: `desktop/src/main/signed-feed.ts`. Owed: an export of the esoteria.ai DNS zone showing
each record points at a resource Esoteria controls, any CNAME to a third party (CloudFront, S3, R2,
Vercel) pointing at a live resource (about 1 hour).

### 6.5 Credentials in logs (6.5.1): Meets; log sample owed

> One log filter in the engine removes credentials from every log message, exception text and stack
> before any handler sees it: known key shapes, a bare `token` value, a sign-in's `code=` in an
> address and Atlas's own connect codes. The debug report applies the same filter to the logs it
> carries. The HTTP access log is off, because the OAuth return carries its code in the query.
> Refused requests log only the first part of the path and the reason. The installer prints the
> connect code to the terminal, never to its log file.

Evidence: `atlas/credential_logging.py`; `redact_log()` in `atlas/text_security.py`;
`atlas/credential_shapes.py`; `atlas/debug_report.py`; access log off in `atlas/cli.py`; refusal
logs in `atlas/api/auth.py`; `scripts/install-unix/main.sh`; `tests/test_credential_logging.py`.

Owed: a sample of `~/Library/Logs/Atlas/engine.log` captured during a Google sign-in on the test
setup, showing no token or code (AL1 asks for "a sample from a log captured during a login
process").

### 6.6 Client storage at logout (6.6.1): Meets

> When the user presses Sign out in the Mac app, a meeting still recording first stops and is saved
> to the user's Atlas with any recording waiting to be sent, for up to two minutes; one that can't
> be sent is deleted. Then the app ends the session on the engine (token hash deleted, sockets
> closed), stops its device line, and deletes this computer's token (`client.json`) and its copy of
> the key to this Mac's own engine (`client-here.json`). It deletes the Glances not yet sent, the
> recordings that couldn't be sent, the desktop log and crash reports, and the user's drafts, and
> empties the window's browser storage whole: localStorage, sessionStorage, IndexedDB, Cache
> Storage, service workers, cookies, the HTTP cache, the HTTP auth cache and the spell-check words.
> It puts back only layout settings that hold no user data (sidebar fold, side-pane width,
> update-card state, one-time hints). Each part is deleted whatever became of the others; if one
> can't be, the signed-out screen names it with Try deleting again. A Glance or recording still
> waiting carries the sign-in it was taken under, so no later sign-in sends it.
>
> The user's chats, what Atlas knows and the connections stay in their Atlas engine, which is their
> own data on their own Mac, and the confirm says so.

Evidence: `answerSignOut()` in `desktop/src/main/sign-in.ts` and `NOT_FORGOTTEN` in
`desktop/src/preload/bridge.ts`; `emptyBrowserStorage()` in `desktop/src/main/browser-storage.ts`;
`sendMeetingsBeforeSignOut()` in `desktop/src/main/meetings/index.ts`;
`desktop/src/main/glances/outbox.ts`, `desktop/src/main/meetings/outbox.ts`,
`desktop/src/main/whose-sign-in.ts`; `desktop/src/renderer/store/sign-out.ts`,
`desktop/src/renderer/store/kept.ts`; `desktop/stored-values.json`. Proven in the Linux verify
container with a self-hosted engine (`verify-atlas up --self-hosted`): the recording, the partial
wipe with Try deleting again, and the other-computer cases.

`CHECK:` run Sign out and Sign in on this Mac once on the test Mac's release build before sending
this file. They have been proven only in the Linux container so far.

**A key ended elsewhere: Honest answer.** When the key is ended from another computer (its Sign
out, or `atlas setup` making a new key), this computer only forgets the drafts typed here:

> A Sign out the user didn't press on this computer doesn't wipe it, because the user here didn't
> choose to. The app forgets what was typed here and keeps its log, so a debug report can still
> show why it was signed out. Its waiting Glances and recordings carry the sign-in they were taken
> under, so no other sign-in sends them.

**Coding jobs: Honest answer.** Sign out keeps them.

> Coding jobs are the user's own code changes, kept in a folder in their home that they can open
> and delete; they hold no credentials, and Sign out leaves them as it leaves the user's documents.

Evidence: the "Coding jobs stay" part of
`docs/adr/2026-12-07-ending-the-engines-token-closes-the-sockets-it-opened.md`.

### 6.7 Secrets storage (6.7.1): partly Meets; Honest No for the rest

> Atlas runs on the user's own Mac for that user alone, so its secrets never sit on a shared server.
> OAuth tokens, AI keys and saved passwords are encrypted with AES-256-GCM under a key derived
> (HKDF-SHA256) from a 256-bit Vault key kept in the user's macOS login Keychain; the engine refuses
> to start without it. Other service keys (in `keys.env`) and the app's local engine token (in
> `client.json`, and `client-here.json` while the app uses an engine on another computer) are
> stored in plain files readable only by the user's macOS account (mode 0600, in a 0700 folder),
> under FileVault. Access control is the operating system's: only the user's account can read them,
> and the Keychain asks before another program reads the Vault key. Atlas doesn't log reads of
> secrets separately; the engine is the only reader. The Google desktop client's secret in
> `keys.env` is not confidential under Google's rules for installed apps.

Evidence: `atlas/integrations/tokens.py`; `atlas/key_file.py`; `atlas/integrations/built_in_apps.py`;
`_setup()` in `atlas/cli.py`; `scripts/install-unix/services.sh`.

If the lab wants more: move the app's engine token from `client.json` to the Keychain (about 1 day;
the installer and the app both change).

## Scanner findings to answer before the lab sees them

1. Gitleaks: 0 findings in the tree and 0 in the full history. About 43 test files hold made-up keys
   in real shapes (`sk-ant-`, `ghp_`, `xox*-`, `GOCSPX-`, `ya29.`, `AKIA`, private key headers);
   `.gitleaks.toml` skips each by its value or by a mark no real key has, so a real key pasted into
   a test is still a finding.
2. Bandit's two "trojan source" hits were invisible characters written literally in patterns that
   strip them. They are written as escapes now (`atlas/integrations/mail_quoted.py`,
   `atlas/memory/threats.py`).
3. Bandit's 517 SQL-string warnings: the ADR named under 5.1.8.
4. `chmod 0o666` on a socket in `atlas/machines/socket.py`: hosted only, out of scope, and the socket
   checks its peer's credentials.
5. `yaml.load` in `atlas/store/rolodex_top_block.py` uses a `SafeLoader` subclass.
6. `new Function` in `cloud_computer/run_code/worker.mjs`: see 5.1.3.

## The scans

The engine was the target: an Atlas engine with a seeded profile and a Canvas, in the Linux verify
container, reached with the profile's token. OWASP ZAP ran three authenticated scans, each adding
`Authorization: Bearer <token>` to every request:

- an active scan at normal attack strength;
- an active scan at high attack strength;
- an API scan, from a route description generated from the engine for the scan (the engine serves
  none).

Each found 0 High and 0 Medium. Two Lows are left, with these answers:

1. **CSP: Notices (10055), "Unrecognized directive webrtc", on `/canvases/{file_id}` only.**

   > The Canvas page's policy includes `webrtc 'block'`, a directive of the CSP Level 3 draft.
   > ZAP's policy parser doesn't know it, and neither does Chromium, which the Mac app is built on:
   > it ignores the directive and applies the rest of the policy unchanged, so the directive weakens
   > nothing, and it doesn't block WebRTC either. The Canvas compiler's check is what keeps a
   > Canvas from WebRTC (see "WebRTC in a Canvas" under 5.1.7). The rest of that policy runs only
   > the page's own scripts and style by a nonce made for each answer, loads nothing from any
   > origin (`default-src 'none'`), sandboxes the page to scripts alone with an opaque origin, and
   > lets only the engine's own pages frame it.

2. **Unexpected Content-Type was returned (100001), API scan only.**

   > This rule is a script in ZAP's API scan that flags every response whose type is not JSON, XML,
   > YAML, text/plain or application/octet-stream, without reading the route description. The
   > description the scan used describes these routes as what they return: the sign-in return
   > pages (`/`, `/oauth/callback`), the admin link page (`/connect/{token}`), the share page
   > (`/shared/{link}`) and the Canvas page (`/canvases/{file_id}`) as text/html, and the debug
   > report (`POST /client/debug-report`) as application/zip. Each answer carries its stated
   > Content-Type with `X-Content-Type-Options: nosniff`.

The informational notes are answered under 2.1 (the debug report's `session` parameter) and 5.1.7
(the Canvas page's `theme` parameter); the "Base64 disclosure" note is the Canvas page's nonce.

The unauthenticated pass (3.1.1) and the SSRF, picture and WebRTC probes (5.1.5, 5.1.7) are in the
same evidence pack.

`CHECK:` the scans ran on the branch heads in the Linux container. Re-run them on the release build
if the lab wants output from that exact build: `scan_engine.py`, `zap-plan.yaml` and
`zap-scan.sh` in the evidence pack's scripts do it.

If the lab wants Burp Suite instead, the same target and seeds work:

1. On a test Mac's dedicated user account, install the release, connect the test Google account
   and add the capped AI key, so the routes have data behind them.
2. Read the engine token, which the app uses, from that account's own profile:
   `python3 -c 'import json, pathlib; print(json.loads((pathlib.Path.home() / ".atlas/client.json").read_text())["token"])'`
   Treat it as a secret. Run this only in the test account, never in an account with real data.
3. In Burp Suite, load the ADA's Burp audit scan configuration (`ADA Burp Audit Scan
   Configuration.json` from the App Defense Alliance's CASA repository). Add a session handling
   rule that adds `Authorization: Bearer <token>` to every request in scope, with
   `http://127.0.0.1:8700` as the only target in scope.
4. Seed the site map by hand, since the engine serves no pages to crawl: `GET /health`,
   `GET /client/compatibility`, `GET /`, `GET /oauth/callback?state=x&code=x`, `GET /connect/x`,
   `GET /shared/x`, `GET /canvases/<a Canvas's file id>`, `POST /client/debug-report`,
   `POST /client/crashes`, `POST /events/google/x`, `POST /account/sign-out` (last, as it ends the
   token), and the WebSockets `/ws`, `/device`, `/voice/dictate` with the subprotocol
   `atlas-bearer.<token>`.
5. Run the audit and export the report (HTML and XML). Each DAST test case passes when the report
   shows none of the Burp issue IDs the testing guide lists for it. Almost every action is JSON-RPC
   over the `/ws` WebSocket, which Burp's scanner barely fuzzes; say so in the cover note.
6. After the scan, end the token: Sign out of Atlas in the app, then Sign in on this Mac.

## What to give the lab

AL1 means the lab reads evidence; it doesn't install Atlas. Give it:

1. This file, with every `CHECK:` and `TODO` resolved.
2. The evidence pack: the three ZAP reports, the unauthenticated pass, the SSRF, picture and WebRTC
   probes, the gitleaks output for the tree and the history, and the advisory check's output; then
   the log sample and the DNS export once made.
3. The ADRs this file cites, starting with the SQL one.
4. The release build's version, and a link to the public source at that version.

If the lab asks to see the app working, or wants to run its own scan, give it a test setup of its
own:

- **A dedicated test Mac setup.** A macOS user account made for the lab on a Mac of ours, or
  instructions to make one on theirs, with Atlas installed fresh. Never a profile with real data.
- **A test Google account** made for the assessment, with sample mail, events and files. Not the
  reviewer's own account and not a real person's.
- **An AI key with a spending limit** (about 20 USD) at the provider, made for the assessment and
  revoked after it.

## Renewal log

Update this every assessment. Next year's assessment starts from here: re-check each No, and keep
each promise or say why not.

### 2026-12 (first assessment)

What we answered No, and the compensating control:

1. 4.1.1 and 4.1.2: no TLS on the engine's own port; loopback by default, and the user's network or
   Tailscale for `--listen`.
2. 2.2 and 2.3.3: the engine token has no expiry; it is stateful, hashed, ends at Sign out, and
   stays on the Mac.
3. 2.2.1: signing back in on this Mac needs only the logged-in macOS user, the same trust as the
   first setup; no route makes a key, and the app never replaces a key another computer uses.
4. 6.6: a key ended from another computer forgets only what was typed here; coding jobs stay at
   Sign out as the user's own work.
5. 6.7: `keys.env`, `client.json` and `client-here.json` are plain files with mode 0600; no log of
   secret reads.
6. Mail at rest: not encrypted by Atlas; relies on FileVault, credentials sealed.
7. 5.1.7: the Mac app's Canvas frame allows inline code, but nothing on the network can reach it;
   CSP's `webrtc 'block'` isn't enforced by Chromium, and the Canvas compiler's check is what keeps
   WebRTC out.
8. 5.1.3: model-written browser scripts are the one dynamic code path, sandboxed.

Decided for this assessment:

- 2026-12-08: the Mac app shows Sign out, so 2.2.1 and 6.6 meet.
- 2026-12-08: the Mac app's desktop client has a Google Cloud project of its own.
- 2026-12-08: signing out of another computer's Atlas deletes this app's copy of this Mac's engine
  key and doesn't end it.
- 2026-12-12: direct DeepSeek, direct Kimi and direct Gemini API keys are blocked for Google data;
  OpenRouter enforces `data_collection: "deny"`; consumer Claude and ChatGPT subscriptions require
  explicit opt-out confirmation before Connect Google opens.
- 2026-12-12: self-hosted Web UI routes (`/sign-in`, `/app`, `/web/*`) hardened with SHA-256 hashed
  style CSP (no `'unsafe-inline'`), CSP + `Referrer-Policy` on `/app`, and per-client `POST /sign-in`
  failure throttling.

What we promised (fill in from the lab's questions and our answers):

- `CHECK:` add each commitment made to the lab here, with who owns it and by when.

Lab, date of the Letter of Assessment, and its expiry: `CHECK:` fill in.
