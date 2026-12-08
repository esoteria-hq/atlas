# CASA answers for the Atlas Mac app

Answers and evidence for the CASA assessment at assurance level AL1 (a verified self-assessment):
the lab reads our written answers, code and scan output against each test case of the App Defense
Alliance's CASA testing guide; it doesn't test the app itself. One section per requirement, 1.1 to
6.7. Each says whether it applies, the answer to give the lab, the evidence, and the status.

Status words:

- **Meets**: true on `main` today.
- **Meets after merge**: true once the named branch is on `main`. Merge before sending this file.
- **Honest No**: Atlas doesn't do what the test case asks; the answer gives the compensating
  controls.
- **N/A**: the test case describes something Atlas doesn't have.
- **Evidence owed**: the answer is ready, but the lab also wants an artifact nobody has produced
  yet.

Evidence is named by file and function rather than line, so it survives edits. The code was read
on `main` at 374161744 (2026-12-08) and on the branches named. Most of it comes from the gap map
made the same week, with the route and SSRF probes it ran.

## Scope

Give the lab this sentence for what is assessed:

> This assessment covers the Atlas Mac app and the Atlas engine it installs on the user's own Mac,
> which together use Esoteria's Google OAuth desktop client. Esoteria's hosted Atlas service is a
> separate deployment that this app does not use, and is out of scope.

What that leaves out of the evidence: `atlas/gateway`, `atlas/machines`, `infra/`, cloud computers
on EC2, and shares and admin links served through the gateway.

`CHECK:` if the developer gives the Mac app its own Google Cloud project (see
[README.md](README.md)), say so here: the project then holds only the Mac app's client.

For 1.1, 1.2, 1.3, 2.2.2 and 3.3:

> The Atlas Mac app has no user accounts, passwords, verification codes or administrative
> interface. It serves the one macOS user who installed it, on that Mac.

For 2.3.1, 2.3.2 and 2.3.4:

> The engine uses no cookies and issues no JWTs. It authenticates each request with a bearer token
> in the Authorization header, or the WebSocket subprotocol for sockets.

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

### 2.1 No secrets in URLs (2.1.1, DAST): Meets; evidence owed

> The engine reads its token only from the `Authorization: Bearer` header or the
> `atlas-bearer.<token>` WebSocket subprotocol, never from a URL. The app sends it the same two
> ways. Two URLs carry one-time values by design: the OAuth return carries the provider's one-time
> authorization code, as OAuth requires (and the engine's access log is off for that reason), and
> the cloud computer's screen stream carries a single-use, short-lived ticket for that stream; the
> session token rides in the subprotocol beside it.

Evidence: `atlas/bearer.py`; `desktop/src/shared/engine-client.ts`,
`desktop/src/shared/client-version.ts`; `atlas/api/screen_ws.py`; access log off in `atlas/cli.py`
(`serve`). Owed: the authenticated scan (see "The authenticated scan").

### 2.2 Session invalidation (2.2.1 to 2.2.3)

**2.2.1 Logout: Honest No until the developer decides.**

What exists: `POST /account/sign-out` deletes the token's hash and closes every socket that token
opened (code 1008); every later request is refused with "the profile has no token". The app's sign
out calls it, stops its device line, deletes the token files and clears what the window kept (see
6.6). Evidence: `add_sign_out_route()` and the token check in `atlas/api/auth.py`;
`answerSignOut()` in `desktop/src/main/sign-in.ts`.

The gap: the Mac app doesn't show Sign out on a self-hosted engine. `AccountTab()` in
`desktop/src/renderer/app/settings/AccountTab.tsx` hides it (`signsOut = changes && !selfHosted`),
although `SignOut()` already has the self-hosted words ("This signs out every computer that uses
this Atlas, this one too. To sign back in, run atlas setup on ...").

`TODO(developer decision):` show Sign out in the self-hosted Mac app before the lab. It is a
one-line change plus a test, and turns 2.2.1 and 6.6 into Meets. If it stays hidden, the answer is:

> The engine's session is ended by running `atlas setup` again on the Mac, which replaces the
> token's hash so the old token is refused, or by the uninstaller. Atlas has no account to log out
> of; the token stands for the macOS user's own login.

`CHECK:` in that case, test that `atlas setup` closes sockets the old token opened; the
sign-out route does, `atlas setup` may not.

**Expiry: Honest No, with the reason.**

> The engine's token is a stateful, server-side-revocable credential: the engine keeps only its
> SHA-256 hash and compares in constant time. It is created when the user sets up Atlas on their Mac
> and ends at sign-out, which deletes the hash and closes open connections. It doesn't expire on a
> timer, because the engine acts for the user in the background (scheduled routines, new email) and
> the app reconnects to it after sleep and restarts. In the default setup it never leaves the Mac,
> and it is stored readable only by the user's macOS account.

2.2.3 (stateless tokens) doesn't apply: the token is stateful.

**Connections at sign-out.** Sign-out doesn't disconnect Google or other apps, by design. Removing a
connection revokes it at the provider first (Google's revoke endpoint), then deletes its tokens.
Evidence: `remove_connection()` in `atlas/api/connections.py`; `revoke` in
`atlas/integrations/google.py`.

**2.2.2 Password change: N/A.** Atlas has no passwords. Changing the Google password makes Google
revoke Gmail-scoped refresh tokens itself (Google's behaviour).

### 2.3 Session tokens (2.3.1 to 2.3.4)

- **2.3.1, 2.3.2 Cookie flags: N/A.** The engine sets no cookies. Custom MCP clients are built
  without cookies (`atlas/integrations/providers.py`, `custom_http`).
- **2.3.3 Session tokens, not static keys: Meets, with the 2.2 answer.** The token is minted fresh at
  each setup (`secrets.token_urlsafe(32)`) and ends at sign-out. It is long-lived; see 2.2.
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

### 3.1 Access control (3.1.1 to 3.1.6): Meets; 3.1.2 meets after merge

**3.1.1 to 3.1.3:**

> The engine serves one user: the macOS user who installed it. One middleware in front of every
> HTTP route and WebSocket refuses any request without that user's token with 401, before any
> handler runs. The exceptions are five kinds of request that a browser or a provider makes without
> the token, and each is authorised by its own secret: an OAuth state the engine minted, a random
> admin approval link, a random share link, a provider's HMAC signature, or a coding job's own
> token. There are no roles: the token holder owns all data in the profile. Access control fails
> closed: a missing token file refuses every request, and any other read error stops the engine.

Evidence:

- The middleware: `atlas/api/app_routes.py`, `atlas/api/auth.py`.
- Measured in the gap map's route probe: every HTTP route answers 401 without the token (including
  `/openapi.json`, `/docs`, `/redoc`, `/health`, `/client/compatibility`, `POST /client/crashes`,
  `POST /client/debug-report`, `PUT /recordings/{id}/audio`, `POST /account/sign-out`,
  `/canvases/{file_id}`, and probes of `/static/`, `/assets/`, `/.git/`), and every WebSocket
  (`/ws`, `/voice/dictate`, `/voice/compose`, `/device`, `/screen`, `/mac-route`) refuses no token
  and a wrong one.
- The five token-free kinds: `GET /` and `GET /oauth/callback` (state check in
  `atlas/sign_in_return.py`, `atlas/api/sign_ins.py`); `GET /connect/{token}`
  (`atlas/api/admin_links.py`, hashed, 7 days); `GET /shared/{link}` (`atlas/api/shares.py`);
  `POST /events/{provider}/{route}` (random route from `atlas/source_event_route.py`, and each
  provider's signature checked with `hmac.compare_digest` in `atlas/api/*_events.py` and
  `atlas/api/messaging_callbacks.py`); `POST /model-relay/...` (`atlas/api/model_relay.py`).

**3.1.2, after merge of `vivekvkashyap/casa-engine-round-two`:** a self-hosted engine makes no share
links and opens no share, so the gateway-only viewer header it used to trust is never read. On
`main` today, `/shared/{link}` trusts `X-Atlas-Viewer` with no gateway in front; low risk (a
self-hosted engine can't make a share, and links are 256-bit random), fixed by the branch
(`atlas/api/shares.py`, `tests/api/test_self_hosted_shares.py`).

**3.1.4 IDOR:**

> Each engine holds one user's data. Every path parameter is a server-issued UUID or opaque id,
> looked up in that user's own database; no parameter can name another user's data, because none
> exists in the engine.

Evidence: `atlas/api/recordings.py` (typed `UUID`), `atlas/store/message_files.py`,
`atlas/store/published_files.py` (uuid4 names).

**3.1.5 CSRF:**

> There are no cookies or other ambient credentials. The token travels in a header or WebSocket
> subprotocol that a cross-site page can't set or read, which also rules out cross-site WebSocket
> hijacking. The token-free routes each check their own one-time secret.

Evidence: `atlas/bearer.py`.

**3.1.6 Directory listing:** no static file mount exists in the engine (measured: the route list
has none, and `/static/`, `/assets/` and `/.git/` answer 401).

### 3.2 OAuth (3.2.1, 3.2.2): Meets

> Atlas uses the OAuth 2.0 authorization code flow with PKCE (S256) for every provider that supports
> it, Google included; no implicit or password grant exists. Each sign-in gets a fresh 256-bit random
> state, held by the engine, accepted once, and expired after 10 minutes. The redirect URI is fixed
> by the engine for each provider (for Google's desktop client, the RFC 8252 loopback address of
> the engine on the user's Mac, `http://127.0.0.1:<port>`) and is never taken from a request. The
> return page shows fixed text and never redirects onward. The app opens provider sign-in pages
> only from an allow-list.

Evidence: `pkce()` and `consent_url()` in `atlas/integrations/oauth.py` (verifier
`secrets.token_urlsafe(64)`, `code_challenge_method` S256, `response_type` code); `mint_state()`
and `loopback_return()` in `atlas/sign_in_return.py` (`v1.<profile>.<token_hex(32)>`); single use
and 600-second expiry in `atlas/api/sign_ins.py`; the Google connector's `Loopback("127.0.0.1")` in
`atlas/native_connectors.py`; the page's headers (`default-src 'none'`, `no-store`) in
`atlas/sign_in_return.py`; the allow-list in `desktop/src/main/sign-in.ts`.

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

### 5.1 Input validation (5.1.1 to 5.1.10): Meets; 5.1.5 hardening after merge; scan owed

Most of these are DAST cases: the authenticated scan is the evidence. What the code shows:

- **5.1.1 parameter pollution, 5.1.6 XML:** untrusted XML goes through `defusedxml`; ruff bans the
  standard parsers (`pyproject.toml`, banned-api list).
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
- **5.1.7 XSS:** one `dangerouslySetInnerHTML`, fed only bundled SVG paths
  (`desktop/src/renderer/components/icon.tsx`). Markdown renders with `skipHtml`
  (`desktop/src/renderer/components/markdown.tsx`). Email HTML, pages Atlas made and MCP views
  render in sandboxed iframes on the `atlas-page:` scheme with no `allow-same-origin` and
  `default-src 'none'` (`desktop/src/main/sealed-pages.ts`). The window's CSP is
  `default-src 'self'; script-src 'self'` (`desktop/src/renderer/index.html`).
- **5.1.8 SQL:** every value is bound with `?`. SQL text is built only from code constants: lists of
  placeholders, quoted state names from code, a choice between two code strings, column lists from
  code. After merge of `vivekvkashyap/casa-engine-round-two`, the written answer to bandit's 517
  SQL-string warnings is that branch's decision record "SQL text is built from code and every value
  is bound" (dated 2026-12-08, in `docs/adr/`); give the lab that file.
- **5.1.9 OS commands:** no `shell=True`, `os.system` or `os.popen`; every subprocess takes an
  argument list.
- **5.1.10 file inclusion:** file names are uuid4 or checked patterns; file reads on the Mac go
  through a resolver that checks the real path against the folders the user switched on
  (`atlas/api/engine_file_reach.py`).

**5.1.5 SSRF.**

> Every URL that comes from a user, the model, an email or a web page is fetched through a guard
> that allows only https to public addresses: it refuses localhost, single-label names and any
> address that isn't global, resolves the name and refuses if any answer isn't public, then
> connects to exactly the address it checked, so DNS rebinding can't swap it; redirects are checked
> hop by hop. Atlas's own browser runs behind a proxy that applies the same rule to every request,
> loopback included. Web search with a key goes through the search provider's servers, so nothing
> on the Mac connects to the URL.

Evidence: `atlas/integrations/public_address.py`, `atlas/integrations/public_network.py`
(`PublicOnly`, `PublicTransport`); `cloud_computer/cloud_computer/this_computer.py`,
`cloud_computer/cloud_computer/browser_proxy.py`; `desktop/src/main/mac-route/public-address.ts`.
Measured in the gap map's probe: refused 127.0.0.1, localhost, plain http, 169.254.169.254, `[::1]`,
`[::ffff:127.0.0.1]`, decimal and hex encodings of 127.0.0.1, 10.0.0.1, names answering private or
loopback addresses, a name with one public and one loopback answer, and a public name redirecting to
a private one.

After merge of `vivekvkashyap/casa-engine-round-two`:

- The engine's guard refuses NAT64 addresses (`64:ff9b::/96`) and the rest of the reserved IPv6
  blocks, as the browser service's and the app's guards already do (the browser service's
  `is_public()` in `cloud_computer/cloud_computer/public_address.py` refuses reserved addresses,
  and NAT64 sits in `::/8`). On `main` the engine lets NAT64 through (measured).
- Pictures inside an email are fetched from the exact address their name was checked at
  (`atlas/approvals/email_original.py`). On `main` the name is looked up twice.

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

### 5.2 Untrusted files (5.2.1): Meets

> Uploads are limited to an allow-list of endings and media types. Every file is parsed in a
> separate process with limits on input size, expansion, members, entries, output, memory and time.
> Nothing uploaded is executed. HTML a user uploads or Atlas makes is shown only in the sandboxed
> frame described under 5.1.7, and downloads are served as attachments with `nosniff` and a strict
> CSP.

Evidence: `atlas/store/message_files.py`, `atlas/file_kinds.py`, `atlas/file_limits.py`,
`atlas/integrations/file_parse.py`, `atlas/integrations/document_worker.py`, `atlas/api/shares.py`.

## 6 Configuration

### 6.1 Dependencies (6.1.1): Meets after merge; scan output owed

After merge of `vivekvkashyap/casa-dependency-upgrades`: every package Atlas ships (the engine's,
the browser service's, the app's runtime dependencies and Electron) is checked against OSV in CI,
and the check fails on any advisory rated high or critical (`scripts/check_advisories.py`, run by
`scripts/check`). The same branch upgrades the packages it flagged: pypdf 6.21.4, aiohttp 3.14.5,
certifi, pyasn1, soupsieve, Electron 44.12.1, and the app's build tools.

> Atlas's CI checks every shipped package against the OSV database on each change and fails on any
> advisory rated high or critical by GitHub's advisory database. The attached output is from the
> release we submit.

Owed: the check's output for the release build (or an OWASP Dependency-Check report if the lab
wants that tool), with a written reason for any advisory it accepts.

### 6.2 Debug modes (6.2.1): Meets; docs pages after merge

> The engine runs with FastAPI's debug mode off; no handler returns a stack trace, and unexpected
> errors return a fixed message. Release builds of the app refuse a debugging port or pipe and set
> Electron's fuses; DevTools open only in development or when the user creates a `developer` file
> in the app's data folder.

Evidence: `atlas/api/app.py`, `atlas/api/ws.py`; `desktop/src/main/release-debugging.ts`,
`desktop/src/main/developer.ts`. After merge of `vivekvkashyap/casa-engine-round-two`, the engine
serves no API documentation pages or schema (`/docs`, `/redoc`, `/openapi.json` are 404); on `main`
they need the token but exist.

### 6.3 Origin header (6.3.1): Meets

> The engine has no CORS layer and makes no decision on the Origin header. Browsers therefore refuse
> every cross-origin read. Authentication is the bearer token alone.

Evidence: no `Origin` handling in `atlas/` (grep).

### 6.4 Subdomain takeover (6.4.1): evidence owed

Applies to the Esoteria hosts the Mac app depends on: the update feed (`CHECK:` its host, the
`ATLAS_DESKTOP_UPDATE_URL` repository variable; downloads.esoteria.ai for the Linux installer),
esoteria.ai (privacy policy, Slack's sign-in bounce) and atlas.esoteria.ai (the app's default
server address, `desktop/src/main/connection.ts`).

> Updates are signature-checked before they install, which limits the damage of a takeover of the
> feed host.

Evidence: `desktop/src/main/signed-feed.ts`. Owed: an export of the esoteria.ai DNS zone showing
each record points at a resource Esoteria controls, any CNAME to a third party (CloudFront, S3, R2,
Vercel) pointing at a live resource (about 1 hour).

### 6.5 Credentials in logs (6.5.1): Meets; wider scrubbing after merge; log sample owed

> One log filter in the engine removes credentials from every log message, exception text and stack
> before any handler sees it. The HTTP access log is off, because the OAuth return carries its code
> in the query. Refused requests log only the first part of the path and the reason. The installer
> prints the connect code to the terminal, never to its log file. Debug reports mask Google tokens.

Evidence: `atlas/credential_logging.py`, `atlas/text_security.py`; access log off in `atlas/cli.py`;
refusal logs in `atlas/api/auth.py`; `scripts/install-unix/main.sh`. After merge of
`vivekvkashyap/casa-engine-round-two`, the scrubber also removes a bare `token=` value, a query's
`code=` and connect codes (measured passing through on `main`).

Owed: a sample of `~/Library/Logs/Atlas/engine.log` captured during a Google sign-in on the test
setup, showing no token or code (AL1 asks for "a sample from a log captured during a login
process").

### 6.6 Client storage at logout (6.6.1): Meets after merge, if Sign out is shown

After merge of `vivekvkashyap/sign-out-clears-the-app`:

> At sign-out the app ends the session on the engine (token hash deleted, sockets closed), deletes
> this computer's tokens (`client.json` and `client-here.json`), the Glances not yet sent, the
> desktop log and unsent crash reports, and the user's drafts, and empties the window's browser
> storage whole: localStorage, sessionStorage, IndexedDB, Cache Storage, service workers, cookies,
> the HTTP cache, the HTTP auth cache and the spell-check words. It keeps only layout settings that
> hold no user data (sidebar fold, side-pane width, update-card state, one-time hints), restored
> after the wipe. Meeting recordings not yet uploaded stay, but each carries whose sign-in it was
> made under, and only that sign-in can send it.

Evidence: `answerSignOut()` in `desktop/src/main/sign-in.ts`; `emptyBrowserStorage()` in
`desktop/src/main/browser-storage.ts`; `desktop/src/main/glances/outbox.ts`,
`desktop/src/main/meetings/outbox.ts`, `desktop/src/main/whose-sign-in.ts`;
`desktop/src/renderer/store/sign-out.ts`; `desktop/stored-values.json`. Proven in the Linux verify
container, runs `2026-12-08-07-47-20-35` (main) and `2026-12-08-08-12-34-35` (branch).

On `main` today, sign-out leaves the Glance outbox, the browser storage and `client-here.json`.

This answer needs Sign out to be reachable in the self-hosted Mac app: see the 2.2.1 decision.

### 6.7 Secrets storage (6.7.1): partly Meets; honest answer for the rest

> Atlas runs on the user's own Mac for that user alone, so its secrets never sit on a shared server.
> OAuth tokens, AI keys and saved passwords are encrypted with AES-256-GCM under a key derived
> (HKDF-SHA256) from a 256-bit Vault key kept in the user's macOS login Keychain; the engine refuses
> to start without it. Other service keys (in `keys.env`) and the app's local engine token (in
> `client.json`) are stored in files readable only by the user's macOS account (mode 0600, in a
> 0700 folder), under FileVault. Access control is the operating system's: only the user's account
> can read them, and the Keychain asks before another program reads the Vault key. Atlas doesn't
> log reads of secrets separately; the engine is the only reader. The Google desktop client's
> secret in `keys.env` is not confidential under Google's rules for installed apps.

Evidence: `atlas/integrations/tokens.py`; `atlas/key_file.py`; `atlas/integrations/built_in_apps.py`;
`_setup()` in `atlas/cli.py`; `scripts/install-unix/services.sh`.

If the lab wants more: move the app's engine token from `client.json` to the Keychain (about 1 day;
the installer and the app both change).

## Scanner findings to answer before the lab sees them

1. About 43 test files hold made-up keys in real shapes (`sk-ant-`, `ghp_`, `xox*-`, `GOCSPX-`,
   `ya29.`, `AKIA`, private key headers). After merge of `vivekvkashyap/casa-engine-round-two`,
   `.gitleaks.toml` skips them; run gitleaks over the full history before the repository goes
   public, and rotate anything real it finds.
2. Bandit's two "trojan source" hits are invisible characters written literally in patterns that
   strip them. After merge of the same branch they are written as escapes
   (`atlas/integrations/mail_quoted.py`, `atlas/memory/threats.py`).
3. Bandit's 517 SQL-string warnings: the ADR named under 5.1.8.
4. `chmod 0o666` on a socket in `atlas/machines/socket.py`: hosted only, out of scope, and the socket
   checks its peer's credentials.
5. `yaml.load` in `atlas/store/rolodex_top_block.py` uses a `SafeLoader` subclass.
6. `new Function` in `cloud_computer/run_code/worker.mjs`: see 5.1.3.

## What to give the lab

AL1 means the lab reads evidence; it doesn't install Atlas. Give it:

1. This file, with every "after merge" branch merged and every `CHECK:` and `TODO` resolved.
2. The authenticated scan report (below), the dependency check output, the log sample and the DNS
   export.
3. The release build's version, and a link to the public source at that version.

If the lab asks to see the app working, or wants to run its own scan, give it a test setup of its
own:

- **A dedicated test Mac setup.** A macOS user account made for the lab on a Mac of ours, or
  instructions to make one on theirs, with Atlas installed fresh. Never a profile with real data.
- **A test Google account** made for the assessment, with sample mail, events and files. Not the
  reviewer's own account and not a real person's.
- **An AI key with a spending limit** (about 20 USD) at the provider, made for the assessment and
  revoked after it.

## The authenticated scan

The engine is the scan target: `http://127.0.0.1:8700` on the test Mac, with the token. Run it
after the "after merge" branches are on the release build.

1. On the test Mac's dedicated user account, install the release, connect the test Google account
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
   `GET /shared/x`, `GET /canvases/x`, `POST /client/debug-report`, `POST /client/crashes`,
   `POST /events/google/x`, `POST /account/sign-out` (last, as it ends the token), and the
   WebSockets `/ws`, `/device`, `/voice/dictate` with the subprotocol `atlas-bearer.<token>`. Then
   use the app for a few minutes through Burp's proxy if possible, so real `/ws` messages appear.
   `CHECK:` whether the Electron app can be pointed at Burp's proxy on the test account; if not,
   replay a few recorded `/ws` JSON-RPC messages by hand.
5. Run the audit and export the report (HTML and XML). Each DAST test case passes when the report
   shows none of the Burp issue IDs the testing guide lists for it.
6. Expect a near-empty report: almost every action is JSON-RPC over the `/ws` WebSocket, which
   Burp's scanner barely fuzzes. That is still the evidence the lab asks for. Say so in the cover
   note.
7. After the scan, end the token: Sign out in the app (once it is shown on a self-hosted engine) or
   `atlas setup` again (`CHECK:` the `atlas` command is at `~/.local/bin/atlas` on a Mac install).

ZAP works too, if the lab accepts it: the same target, a Replacer rule adding the header, and the
same seed list.

## Renewal log

Update this every assessment. Next year's assessment starts from here: re-check each No, and keep
each promise or say why not.

### 2026-12 (first assessment)

What we answered No, and the compensating control:

1. 2.2.1: Sign out hidden in the self-hosted app, unless the developer shows it first. `TODO`:
   record the decision.
2. 2.2 and 2.3.3: the engine token has no expiry; it is stateful, hashed, revocable at sign-out,
   and stays on the Mac.
3. 4.1.1 and 4.1.2: no TLS on the engine's own port; loopback by default, and the user's network or
   Tailscale for `--listen`.
4. Mail at rest: not encrypted by Atlas; relies on FileVault, credentials sealed.
5. 6.7: `keys.env` and `client.json` in plain text with mode 0600; no log of secret reads.
6. 5.1.3: model-written browser scripts are the one dynamic code path, sandboxed.

What we promised (fill in from the lab's questions and our answers):

- `CHECK:` add each commitment made to the lab here, with who owns it and by when.

Lab, date of the Letter of Assessment, and its expiry: `CHECK:` fill in.
