# infra/server: the EC2 server

How the engine runs on the server, one profile per user
(`docs/adr/2026-10-09-ec2-server-mode-one-rep-per-profile.md`).

```
internet ──443──▶ Caddy ──/run/atlas-gateway/gateway.sock──▶ atlas gateway
                                                  │ token → profile (registry)
                                                  ▼
                        /run/atlas/<name>/serve.sock ──▶ atlas serve   (user atlas-<name>)
                                                         atlas worker  (user atlas-<name>, no socket)
```

Each profile runs two units side by side, as its own Linux user and in its own memory cap: its API
(`atlas-serve@<name>`) and its worker (`atlas-worker@<name>`), which runs the profile's jobs, the
rows of its `jobs` table, as they come due (`docs/adr/2026-10-09-jobs-are-rows-not-timers.md`).

A Self-hosted Atlas has no server: `scripts/install.sh` runs the same `atlas serve` for one user on
their own computer, on 127.0.0.1 rather than a socket, under a systemd user unit (or a launchd
agent on a Mac) with this unit's `Restart=always`, stop timeout and watchdog but none of its
sandbox, and no worker (`docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md`).
A change to how `atlas-serve@.service` starts the engine likely belongs in that script's unit too.

| Piece | What it is |
|---|---|
| `provision-ec2.sh` | `install (--domain <name> \| --ci) <release.tar.gz>`: packages, Caddy, uv and a shared Python, accounts and directories, the key file and registry, units, memory ceilings, journald caps, the Caddy config, then a smoke check. Every step is fatal; safe to run again. `update <release.tar.gz>` and `rollback [<commit>]`: see Deploying |
| `profilectl.py`, `profiles.py`, `profile_reset.py` | Installed as `profilectl` (root); `profiles.py` holds what's done to a profile (make, stop, start, migrate, compact, restart, sign out, delete), shared with the builder, and `profile_reset.py` a test profile's reset. `free-plan <email…> [--from <file>] [--until <YYYY-MM-DD>]` (a Free plan: on the guest list until the email first signs in, then built); `plans` (every Account's Plan and Atlas, and the guest list); `end-plan <email>` (a Free plan ends now, so its Atlas locks); `invite <email> [--places <n>]` (the Account's invite link, its places left and its guests; `--places` sets how many guests it takes); `guests` (every invited guest: installed, Gmail, back on day 3, invited anyone, their week, and what they told Esoteria); `set-email <name> <email>` (an existing user's Account takes the email and a Free plan with no end); `create <name>` adds a profile on a Free plan, starts its API and worker, and prints one desktop Device's key once inside the Mac and Windows one-liners; `list` shows each profile's API and worker state, cloud status, Account email and Devices; `rotate-token <name>` (a new profile token, every Device and the shared key signed out, one new Device's line printed; it waits for the API to answer only when the profile runs); `retire-shared-key <name> [--force]` (the key a profile was set up with before Devices stops working; refused until one of its computers has signed in with its own key); `delete <name> [--purge]`; `give-cloud-computer <name>`; `challenges <name>` (its cloud computer's challenge counts by day, site, kind and route, newest day first, read as the profile's user by `atlas cloud-computer challenges`; never wakes it); `migrate [--copy-for <release>]` (every profile's database, each first copied for that release when given, as deploys do, and for a profile made before Devices or Plans a token only the gateway holds and an Account on a Free plan; see Deploying); `compact <name>` (its database rebuilt to give its free pages back to the disk, its API and worker stopped meanwhile; see Deploying); `reset <name> --email <email> [--next-tester [--json]]` (a test profile reset after a backup: Forget everything, and with `--next-tester`, for its next tester, Atlas's own past work and every brief and file it made too, then every computer signed out and one new Device's line printed, as `rotate-token` does; see Resetting a test profile); `restore-databases <release> [--taken-since <epoch>]` (each profile with a copy taken for that release stopped and its database put back to it; run by deploys and rollbacks); `restart` (enables, then restarts, every profile's API and worker but a Locked one's; run by deploys and `set-key`, so a unit a release adds reaches profiles made before it); `work` (the builder, run by `atlas-builder.service`); `instantly-workspace <name>` (the key of the user's workspace in Esoteria's Instantly account, hidden or piped, given to the profile as its Atlas-supplied Instantly connection) |
| `backups.py`, `profile_backup.py` | A profile's database copies, backups and restores (`backups.py`), and `profile-backup` (root): `daily` (every profile, run by `atlas-profile-backups.timer`), `take <name> [--to <folder>]`, `list [<name>]` (a reset's backups among them), `restore <backup> --into <new folder>` (a drill) or `--profile <name>` (the live profile; from a reset's backup, the files it carries too). See Backups |
| `set_key.py` | Installed as `set-key` (root). `set-key NAME` sets one key in the key file, value hidden or piped, then restarts the profiles (`profilectl restart`) and runs the smoke check. The billing Stripe keys, the Accounts Slack webhook and `WEB_BOT_AUTH_KEY` go to `gateway-secrets.env` alone, never the key file, and restart the gateway and the builder (and, for `WEB_BOT_AUTH_KEY`, the machine broker); after a gateway restart the smoke check waits for it to listen again. A different `ATLAS_VAULT_KEY` is refused while any profile's Vault holds an entry |
| `Caddyfile` | TLS for the domain, everything to the gateway's socket, and HSTS on every answer (a browser uses https only for a year). No access log, and the error log drops `Sec-WebSocket-Protocol`, `Authorization`, the `code` in a URI's query and an admin link's path after `/connect/`: the voice token rides the first, a sign-in's one-time code and an admin link the last two |
| `systemd/` | `atlas-gateway.service`, `atlas-builder.service` (root: `profilectl work`), `atlas-serve@.service`, `atlas-worker@.service` (the same sandbox as serve, without a socket; each under systemd's watchdog, see Checking the server), `atlas-profile-backups.service` and `.timer` (root, daily), `atlas.slice` (all profiles; provision writes its ceiling from the machine's memory), `atlas-.slice.d/` (each profile's cap, shared by its API and worker) |
| `conformance/run.py` | Proves isolation from outside, as root: `--create` on a fresh server (CI), read-only otherwise |
| `conformance/caddy.py`, `conformance/probes.py`, `conformance/route_broker.py` | Standard-library gateway client, isolated user probes, systemd facts and route ownership checks |
| `conformance/units.py` | What each profile's API and worker hold to: its own user and home, inside the fleet's ceiling, the key file's keys, and pings that reach systemd's watchdog from inside the sandbox |
| `conformance/profilectl_commands.py` | `--create` only: what profilectl's commands refuse, and `profilectl reset --next-tester` refused for another email, then run twice on a test profile: after each, its units running, the last tester's key answered 401 and the new key 200 at the gateway, and one more backup |
| `conformance/restore_drill.py` | A backup restored into a scratch folder and checked independently: `--create` backs up a stopped test profile and matches its rows and files; otherwise the newest backup on the server is restored and matched against itself unpacked by hand |

## Where things live on the server

| Path | Owner, mode | Holds |
|---|---|---|
| `/opt/atlas/releases/<commit>`, `/opt/atlas/current` | root, read-only to all | Releases from `scripts/release.py`, each with its own `.venv`; `current` is the live one |
| `/opt/atlas/python` | root, read-only to all | The shared Python 3.12 |
| `/srv/atlas/profiles/<name>` | `atlas-<name>`, 0700 | The profile's home; `~/.atlas` is its `ATLAS_HOME` (database, token hash), shared by its API and worker |
| `/srv/atlas/profiles/<name>/.atlas/desktop-crashes/` | `atlas-<name>`, 0700 | The user's desktops' crash reports (minidumps), named `<UTC time>-<random>-<desktop version>.dmp`, the newest 50 kept; read one with `minidump_stackwalk` and that Electron release's symbols |
| `/srv/atlas/profiles/<name>/.atlas/desktop-logs/` | `atlas-<name>`, 0700 | The desktop logs the user sent (Help, Send logs to Esoteria), each upload the log files oldest first, gzipped, named `<UTC time>-<random>-<desktop version>.log.gz` (0600), at most 10 MiB each, the newest 10 kept; the engine logs `kept desktop logs for profile <name>: <n> bytes` as each arrives; read one with `zcat` |
| `/srv/atlas/profiles/<name>/.atlas/atlas.db.pre-<release>` | `atlas-<name>`, as the database | The database as it was just before a deploy of `<release>` migrated it; the deploy's and the live release's kept |
| `/var/backups/atlas/profiles/<name>/<UTC time>/` | root, 0700 | One daily backup: `atlas.db.gz`, `files.tar.gz`, `manifest.json`; the newest seven kept, two once S3 is on |
| `/var/backups/atlas/profiles/<name>/resets/<UTC time>/` | root, 0700 | The backup `profilectl reset` took first, its `files.tar.gz` also holding the files Atlas made, those sent in chats and saved results; never pruned, removed by hand |
| `/etc/atlas/backups.json` | root, 0600 | Optional: the S3 bucket backups also go to (`bucket`, `region`, `prefix`, `kms_key_id`), and how many to keep here (`keep`: by default 2 with a bucket, 7 without) |
| `/etc/atlas/keys.env` | root, 0600 | Server-wide API keys. systemd reads it for each profile service; nothing else can |
| `/etc/atlas/gateway-registry.json` | root:atlas-gateway, 0640 | `{"profiles": {"<name>": {}}}`, written atomically by profilectl; a profile made before Devices keeps its shared key's `token_sha256` there until retired |
| `/var/lib/atlas-gateway/accounts.db` | atlas-gateway, 2770 directory | The gateway's Accounts store (`atlas.gateway.accounts`): each profile's token, which only the gateway presents, and every Device's key hash. profilectl writes it as root with umask 007, so its files stay the gateway's |
| `/etc/atlas/server-url` | root | `https://<domain>`, for the one-liners and the builder's emails |
| `/etc/atlas/email.json` | root | Optional: the builder's emails' sender and SES region |
| `/etc/atlas/gateway.json` | root:atlas-gateway, 0640 | Optional, not secret (`atlas.gateway.settings`): Stripe's Price id for the full Plan (`price`) and for the Own-key plan (`own_key_price`; unset, it isn't offered), the most users this server runs (`most_reps`, by default what its memory holds), the downloads address (`downloads`), and Stripe's publishable key (`stripe_publishable_key`, which turns on Billing's card box) |
| `/etc/atlas/gateway-secrets.env` | root, 0600 | Read by systemd for the gateway, the builder and the machine broker alone: the website's sign-in client keys, the billing Stripe keys, the Accounts Slack webhook, Atlas's Web Bot Auth key (`WEB_BOT_AUTH_KEY`) |
| `/run/atlas/<name>/` | `atlas-<name>`:atlas-gateway, 2750 | The profile's socket; only it and the gateway can enter (tmpfiles.d, recreated at boot) |
| `/run/atlas-gateway/` | atlas-gateway:caddy, 2750 | The gateway's socket; only Caddy can enter |
| `/run/atlas-machines/broker.sock` | root, 0666 | The machine broker's socket: anyone may connect, and the kernel tells it who did |
| `/etc/atlas/machines.json` | root | The broker's AWS settings (see Cloud computers); without it, profiles get no cloud computer |
| `/run/atlas-routes/broker.sock` | root, 0666 | The route broker's socket: anyone may connect, and the kernel tells it who did |
| `/etc/atlas/routes.json` | root | The shared doors an admin sets up once (see Instant notices); without one, that app tells no profile anything |
| `/etc/atlas/langfuse.json` | root, 0644 | Optional: `{"address": ...}`, Esoteria's Langfuse, which `profilectl langfuse-address` writes and copies into every profile's `config.yaml` (and each new one's). The same command writes `/etc/systemd/system/atlas-worker@.service.d/langfuse.conf` (`IPAddressAllow=` that one address) and restarts the workers: a profile's units may reach no private address, and the worker copies Traces to one |
| `/var/lib/atlas-machines/machines.json` | root, 0600 | Each profile's machine (id, private address, key) and its awake hours by month |
| `/etc/systemd/system/atlas-serve@<name>.service.d/cloud-computer.conf` | root | Lets the profile reach its own cloud computer's private address, and no other |

A profile's service sees only its own home and socket directory (the others aren't there), can't
see `/etc/atlas` or other users' processes, can't reach the EC2 metadata service or the tailnet
(`IPAddressDeny`), and is capped at 6 GiB inside the fleet ceiling, slowed from 4 GiB
(`atlas-.slice.d/profile.conf`). Its worker (and the LibreOffice it starts) has the same sandbox
without even its socket directory, and shares that cap. The cap counts the page cache of the
profile's database too, which is why it is well above what the processes use (~700 MB serve,
~250 MB worker): at 1.5 GiB the busiest profile was slowed constantly, ~23 minutes of memory
stall in two weeks. The server's default `most_reps` counts each user at half the cap, 3 GiB,
after 2 GiB for the server itself: 10 on a 32 GiB server. The gateway sees no profile
homes, and reaches the Internet only to sign users in with Google and Microsoft (the same
`IPAddressDeny` as the profiles: no metadata service, tailnet or private network; of this machine's
own addresses only resolved's stub, 127.0.0.53, so it can look up their names). It holds each
profile's token, presenting it
on a Device's behalf, so the profile's own check never sees a Device's key
(docs/adr/2026-10-17-accounts-and-a-key-per-device.md).

OAuth returns, admin links and registered Linear event POSTs reach a profile through separate
verification. The sign-in return is `GET /oauth/callback`, where Google, Microsoft and
Slack send the user's browser back after they connect an account. The gateway forwards it to the profile its
`state` names (each unit runs `atlas serve --profile <name>`), and that profile accepts only a
state it handed out, once, within 10 minutes; anything else gets the same expired-link page
(`docs/adr/2026-10-09-the-gateway-forwards-sign-in-returns.md`). The return address registered
with Google, Microsoft and Slack is `https://<domain>/oauth/callback`; Ramp's MCP sign-in needs the
same address on its allowlist (Esoteria's request on Ramp's MCP redirect form), and `finance.providers`
switches Ramp on once it is. Copper posts its return
there instead: the gateway reads the form (8 KB at most) and sends the browser on to that GET
with the code, state and error alone, a 303 and nothing more
(`docs/adr/2026-10-12-a-sign-in-return-posted-back-is-sent-on-as-a-get.md`).

A Mac's Slack sign-in, `GET /slack/return`, goes without a token and reaches no profile. Slack
returns a distributed app's sign-in only to https, and the Atlas on a user's Mac listens at
loopback, so Esoteria's Slack app "Atlas for Mac" registers `https://atlas.esoteria.ai/slack/return`
as its one redirect URL. Its state is a sign-in's with the Mac engine's port after it
(`v1.<profile>.<64 hex>.<port>`, 1024 to 65535); the gateway answers a 303 to
`http://127.0.0.1:<port>/?` with the code, state, error and error description alone, uncached and
with no referrer, and keeps nothing. Any other state or method gets the expired-link page and
counts toward the throttle; the log line says the path only, and Caddy's error log drops the code
as for every return (`docs/adr/2026-12-04-the-gateway-bounces-a-macs-slack-sign-in.md`).

An admin link, `GET /connect/<profile>.<64 hex>`, which a user sends their finance admin to
connect Stripe for them, goes without a token too. The gateway forwards it to the profile it
names, with the same expired-link page and throttle as a sign-in's return, and never logs the link
(its log line says `/connect/<link>`); the profile accepts only a link it made, within seven days,
that hasn't connected yet, and sends the admin's browser to a fresh sign-in whose return is
`/oauth/callback` as usual
(`docs/adr/2026-10-12-finance-apps-through-mcp-where-reps-can-sign-in-themselves.md`).

A coding job's model call, `POST /model-relay/<profile>/v1/responses`, goes without a Device's
key too: Atlas's coding agent on the cloud computer calls Atlas's model through its profile's model
relay, carrying its job's own token, which the gateway sends on untouched to the profile the path
names for it to check. A path naming no registered profile gets a 404, and that or a token the
profile refuses counts toward the throttle
(`docs/adr/2026-11-07-atlas-s-coding-agent-reaches-the-model-relay-through-the-gateway.md`).

One more path goes without a token, and reaches no profile: `GET /oauth/client.json`, Esoteria's
client description (a client ID metadata document), which the gateway answers itself. An app
whose sign-in server registers no clients but reads a client's description (Affinity) learns Atlas
from it: its address, `https://<domain>/oauth/client.json`, is Atlas's client id there, and it
names `https://<domain>/oauth/callback` as Atlas's one return address, with no secret and PKCE.
The gateway makes both from the host Caddy names in `X-Forwarded-Host`, as each profile makes its
return address, so nothing is configured or registered and they agree for every profile
(`docs/adr/2026-10-12-the-gateway-publishes-atlass-client-description.md`). Sign-in servers may
keep it an hour (`Cache-Control`).

So does `GET /.well-known/http-message-signatures-directory`, Atlas's Web Bot Auth key directory
(`atlas.web_bot_auth`): the public half of `WEB_BOT_AUTH_KEY` as a JWK Set, typed
`application/http-message-signatures-directory+json` and signed with that key for the host Caddy
names. With no key set it answers 404. See Web Bot Auth below.

## Cloud computers

Each user's cloud computer (`infra/cloud-computer/README.md`) is an EC2 instance the machine broker
makes, wakes, puts to sleep and deletes (`atlas machines`, `atlas-machines.service`, root):

```
profile ──/run/atlas-machines/broker.sock (wake)──▶ machine broker ──EC2 API (server's role)──▶ AWS
   │                                                   │ :8791 on the private address (release endpoint)
   └──http://<machine>:8790 (its key)──▶ cloud computer ┘ (key hash and release, as it boots)
```

- **Who may ask.** On the broker's socket the kernel says who connected: root may create, delete,
  list and inspect; a profile (`atlas-<name>`) may only wake its own machine, read its status and
  usage, and follow it (below); anyone else is turned away.
- **Waking.** A profile asks before using its cloud computer. The broker starts a stopped machine
  and answers at once: starting, then ready once the machine's service answers, or why it can't
  wake. The profile tells the orb each step. Profiles start after the broker, and the broker's
  folder outlives its restarts, so a profile always knows it has one. A profile may also wake it
  early, as a run that likely needs it begins (`atlas/harness/early_wake.py`), and names why;
  the broker's log says why each stopped machine was started (`starting <profile>'s cloud
  computer: a link in the request`, or `a step` for a step's own wake).
- **A machine that stops answering.** A machine that is on but whose service has been silent for
  five minutes (on a wake or the minute's watch) is restarted (`ec2:RebootInstances`); still
  silent five minutes later it gets an ordinary stop, so the next wake starts it fresh; silent
  after that too, it stays off and the profile hears it is given up on for half an hour. Each
  step says so to the user, never naming an admin. Seen 2026-10-20: a hung service left a machine running
  and the broker answering "starting" for as long as anyone asked.
- **Network.** A profile's unit denies every private range. profilectl's drop-in allows its own
  machine's address, and an allowed address wins. The cloud computers' security group lets in
  only the server, on 8790. The server's security group lets in only the cloud computers, on 8791
  (the release endpoint).
- **Releases.** A machine takes the server's live release of its service from the release
  endpoint as it boots (`docs/adr/2026-10-10-a-cloud-computer-takes-its-release-from-the-server.md`), so a deploy
  reaches each machine the next time it wakes.
- **Sleep.** Once a minute the broker checks active automation, running commands and recent
  real input. Passive Screen viewers and parked receipts do not keep EC2 awake. The default
  idle grace is five minutes, configurable by the server. Private task profiles, page URLs and
  files remain on the data disk when the machine stops. Before an idle stop the broker asks
  `/machine/prepare-sleep` to recheck activity, close admission and save browsers. Work admitted
  first cancels preparation; later work gets an explicit pre-dispatch refusal and waits for wake.
  Wake/stop decisions serialize per profile. Persisted stop intent prevents a stale AWS running
  response or broker restart from reporting ready during shutdown. An abandoned preparation is
  released by `/machine/resume` only without pending stop intent. A preparation that closed
  admission but went unanswered (a browser save outlasting the broker's 20-second wait, or
  failing) leaves the hold in place; on a machine that stops, the next watch asks again, the
  service answers a hold it already has as prepared, and the stop goes ahead. An unanswered or
  older service without this handshake remains awake; missing evidence is never proof of idle.
  The monthly ceiling remains a separate forced-stop policy. Each profile's engine keeps one
  `follow` asked on the socket; once a stop its watch decided has gone through (a Locked
  profile's sleep too), the broker answers it with the stage a status read then gives (sleeping,
  or out of hours at the ceiling) and a stamp, so every window shows the sleep as it happens.
  The engine asks again naming the stamp, and a stage decided since is answered at once. One
  follow per profile, the newest; one whose engine hangs up is dropped. A status read says
  asleep for a stop still under way, whatever AWS says yet.
- **Awake hours.** At the configured monthly ceiling (initially 200 hours), the broker fences
  new work and asks the service to quiesce: drain commands and save/close browsers. A bounded
  grace period permits that shutdown; after 120 seconds the broker forces the machine to stop.
  Work pauses for the next month or an administrator's allowance change. The service refuses
  claims from the quiesce until it next starts; it starts taking them again whenever the broker
  wakes the machine, which it does only while the machine has hours left.
- **Snapshots.** A broken data disk loses at most a short stretch of the user's work. The broker
  asks EC2 for an incremental snapshot of each machine's data disk (its home folder, Chrome's
  profile and downloads) every 15 minutes while it is awake, and once when the minute's watch
  sees it stopped, whatever put it to sleep. After each one it thins that profile's snapshots:
  every one from the last 24 hours stays, older than that only the newest completed one of each
  UTC day, and none past 7 days, which keeps the count well under EBS's snapshots-per-Region
  quota. The newest completed snapshot is never removed, so a machine asleep for weeks keeps its
  last until a newer one has completed; one still being made stays, and one that errored is no
  backup and is removed. They are crash consistent, tagged `atlas:backup-kind=interval` with the
  profile, and the server's role may delete only those (`machine-data`'s `daily` and
  `migration` points are left alone). A refused snapshot, awake or asleep, is logged and asked
  for again a full interval later (a restarted broker asks for a sleep snapshot at once), and a
  machine woken before its sleep snapshot was taken is snapshotted once the interval since its last
  snapshot is up, not a fresh interval after waking. The cloud computer holds no credential for
  any of this. Restore one with `machine-data restore <profile> --snapshot <id>`.
- **Hibernation.** The current Debian image stops with `hibernate: false`. Changing that requires
  a separately authorized AWS validation of the image, encryption and supported instance setup.
  Local Linux tests do not prove AWS hibernation or overnight recovery.
- **Deletion.** Profile retirement stops durable tasks and disables routines before archive.
  Provisioning intent is recorded before creating a cloud machine. If the broker cannot prove
  deletion, retain the stopped profile and its cleanup marker for a retry.

Setting it up, once, with an admin on the AWS account:

1. Build the machine image (`infra/cloud-computer/README.md`, Building the machine image).
2. A security group for the cloud computers: inbound TCP 8790 from the server's security group,
   nothing else. Add inbound TCP 8791 from that group to the server's security group.
3. Attach `cloud-computers-iam-policy.json` to the server's instance role.
4. Write `/etc/atlas/machines.json` (root) and restart the broker
   (`sudo systemctl restart atlas-machines`):

   ```json
   {"region": "us-east-2", "image_id": "ami-…", "subnet_id": "subnet-…",
    "security_group_id": "sg-…", "private_address": "<server private IP>"}
   ```

   Optional: `instance_type` (t3.medium), `data_disk_gb` (20), `hibernate` (false),
   `awake_hours_a_month` (200), `web_bot_auth` (false; see Web Bot Auth),
   `snapshot_every_minutes` (15), `snapshot_keep_all_hours` (24) and `snapshot_keep_days` (7)
   (see Snapshots).

From then on `profilectl create` makes the profile's machine: a 20 GB encrypted data disk, no
instance role, metadata off. It hands the profile its address and a new key
(`atlas cloud-computer set`), and writes the profile's network drop-in. `profilectl delete`
deletes the machine and both its disks. Without `machines.json` a profile is created without one,
and profilectl says so; once it's set up, `sudo profilectl give-cloud-computer <name>` gives such
a profile its machine and restarts it to reach it (a Locked profile stays stopped).

`sudo profilectl challenges <name>` prints the blocks and challenges the profile's cloud computer
met, by day, site, kind and route (`cloud` or `mac`), newest day first: the data for whether the
Mac route clears blocks the Cloud route meets. Beside each count, how many of those challenges
Atlas attempted itself, how many it passed, and how many it handed to the user with Take over.
It never wakes the machine: an asleep one, or a profile with none, gets one plain line instead.

```text
day         site              kind        route  count  attempted  passed  handed over
2026-10-24  www.linkedin.com  cloudflare  cloud  3      3          1       2
2026-10-24  www.linkedin.com  cloudflare  mac    1      0          0       0
```

## Web Bot Auth

Each cloud computer's Chrome can sign its page loads and API calls with Atlas's one Ed25519 key,
so sites behind Cloudflare that trust signed agents treat it as Atlas rather than an anonymous bot
(`docs/adr/2026-10-29-the-cloud-browser-signs-its-requests-with-atlass-key.md`). The gateway
serves the key directory as soon as the key is set. Machines sign only once `machines.json` says
`"web_bot_auth": true`, from each machine's next boot; the release endpoint then hands every
booting machine the key and this server's address (`/etc/atlas/server-url`).

Setting it up, once, by the developer:

1. Make the key, 32 random bytes in base64url, and set it without showing it:

   ```sh
   python3 -c 'import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode())' \
     | sudo set-key WEB_BOT_AUTH_KEY
   ```

   The gateway and the machine broker restart with it. Keep no other copy: a new key is a new
   registration.
2. Check the directory: `curl -sD - https://<domain>/.well-known/http-message-signatures-directory`
   shows `content-type: application/http-message-signatures-directory+json`, `signature-input:
   binding0=("@authority";req);…;tag="http-message-signatures-directory"` and one key whose
   `kid` is its thumbprint. Cloudflare's validator should pass it:
   `cargo install http-signature-directory && http-signature-directory https://<domain>/.well-known/http-message-signatures-directory`.
3. Register it with Cloudflare: in the Cloudflare dashboard, pick the account, then
   Manage Account → Configurations → Bot Submission Form. Verification Method: Request Signature;
   Validation Instructions: the directory's address above. Describe Atlas as an agent a user
   directs, with many users (Cloudflare's "Intermediary" access), and its purpose (a user's
   sales work: reading pages, signing in where the user asks, filling forms the user approves).
   Follow it under BotBase → Submission history (Waiting For Review, Accepted, Rejected; a
   rejection's reason comes only from Cloudflare Support). Cloudflare asks that the agent obey
   robots.txt and keep reasonable request rates.
4. Once accepted, set `"web_bot_auth": true` in `/etc/atlas/machines.json` and restart the broker
   (`sudo systemctl restart atlas-machines`). Each machine signs from its next boot (it sleeps
   after five idle minutes and boots on its next wake).
5. Check from a machine that has booted since: `https://crawltest.com/cdn-cgi/web-bot-auth`
   opened in its browser answers 200 (verified); 401 means Cloudflare doesn't know the key yet,
   400 that the request wasn't signed. The verify page at
   `https://http-message-signatures-example.research.cloudflare.com` shows what a request carried.

To stop signing, set `"web_bot_auth": false`: each machine removes its copy of the key at its next
boot. To rotate the key, set a new one with step 1 and register the directory again; machines
sign with it from their next boot.

## The website

The release's `web/` is the website's build (`scripts/release.py` runs `bun run web:build`;
`--no-website` leaves it out, as the CI server job does). The gateway serves it
(`atlas.gateway.website`): `/` to a browser signed in as a website Device, with a policy that lets
the page reach this address alone, else to `/sign-in`; `/web/<file>` to anyone (built code, nothing
of a user's). Caddy sends everything to the gateway as before.

## Signing in at the website

Users sign in at `https://<domain>/sign-in` with Google or Microsoft (`atlas.gateway.sign_in`),
using the same two OAuth clients as connections: `set-key GOOGLE_OAUTH_CLIENT_ID` (and its
secret, and `MS_OAUTH_CLIENT_ID`, `MS_OAUTH_CLIENT_SECRET`) also writes them to
`/etc/atlas/gateway-secrets.env` and restarts the gateway, which offers only the providers whose
keys it has. Each client needs one more redirect address, `https://<domain>/sign-in/return`.
Microsoft's app needs the optional ID-token claims `email` and `xms_edov` (Token configuration),
since Atlas trusts a Microsoft email only when Microsoft marks its domain verified. Anyone with a
verified email signs in, which makes their Account; each browser that does is a website Device (30
days unused, 90 at most). What the Account may do is its Plan's to say (below).

## Plans and the builder

The one-time setup of Stripe (test, then live), the Slack webhook, the download bucket and the
desktop release's signing is `scripts/setup-releases-and-payments.sh`, run on an admin's Mac.

An Account's Atlas works only while its Plan is good, which the gateway checks on every request;
otherwise the request gets 402 saying why (no Plan, setting up, full, Locked), which the app shows
(`docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md`). A paid Plan comes
from Stripe (below). An Account pays one subscription: starting a Plan while one is good goes back
to the Plan's page, and a second subscription paid anyway (two Checkouts open at once, from the app
and the site) is cancelled when its event arrives, with a warning in the gateway's log and a
message in the Accounts Slack channel (`ACCOUNTS_SLACK_WEBHOOK`) naming it and its customer, so its
first payment can be refunded by hand in Stripe. Nothing is built until a
Plan starts: then the builder, `atlas-builder.service` (`profilectl work`, root), makes the profile
and its cloud computer, retrying a failed attempt from scratch; a paid build that still fails is
refunded in full. When a Plan ends the builder locks the Account: its API and worker stop and its
cloud computer sleeps, everything kept; a new Plan unlocks it. Ninety days after it ended (warned by email a week before) its profile, data and cloud computer
are deleted; the Account stays, Plan-less. The server runs `most_reps` Atlases at most
(`/etc/atlas/gateway.json`); past that, newcomers join a waiting list, emailed in order as places
free.

```sh
sudo profilectl free-plan sam@acme.com lee@acme.com    # testers: built when each first signs in
sudo profilectl free-plan --from testers.txt --until 2026-12-31
sudo profilectl plans                                  # everyone's Plan and Atlas
sudo profilectl end-plan sam@acme.com                  # a Free plan ends now; it locks
sudo profilectl set-email <name> <email>               # an existing user: their email, free for good
sudo profilectl invite vivek@esoteria.ai               # their invite link, places left and guests
sudo profilectl invite vivek@esoteria.ai --places 30   # the link takes 30 guests from now on
sudo profilectl guests                                 # every guest's week and what they said
```

Every Account has an invite link, good for ten guests unless `--places` says otherwise
(`docs/adr/2026-11-25-an-invite-link-gives-a-free-week-that-starts-in-the-app.md`). A guest opens
it (`/invite/<code>`, a page made for a phone), signs in and holds a place; their free week, a Free
plan of seven days, starts when they first sign in to the desktop app, or when they ask for it in
the browser, and their Atlas is built then. On a full server they wait, the week not started, until
there is room. The user's own phone page (`/invite/<code>/show`, no sign-in: its address
carries the code, which anyone holding can already join through) shows the invite link's QR code
full screen to scan, saved to a phone's home screen as My Atlas invite; Settings › Invite puts it
on their phone by a second code or, through `POST /account/invite/email`, by email.

Each guest whose week starts earns their inviter 3 days, once, at the builder's next sweep (never
at joining, so scans that never install earn nothing): added to a Free plan's end in the Accounts
store, or, on a paid Plan, its next Stripe charge moved 3 days later by setting the subscription's
`trial_end` with `proration_behavior=none` (Stripe's own way to move a billing date: a $0 invoice
now, the days already paid for kept, the monthly charge on the new day from then on). A Free plan
with no end gets nothing, nor does a Plan that ended; a paid Plan in its payment grace, or set not
to renew, waits. The inviter is emailed, and Slack hears it. Stripe is called from the builder,
never the guest's sign-in: a failed call is logged, said to Slack once, and tried again each
minute, the date it asks for kept so a retry after a lost answer moves the charge no further.
`profilectl invite <email>` lists what each guest earned.

Each guest's Free week has a Model allowance: what their model calls on Esoteria's key may cost,
$15 unless `free_week_model_usd` in `/etc/atlas/gateway.json` says otherwise (read at every sweep,
so no restart; `{"free_week_model_usd": 25}`). At each sweep the builder reads, as root and
read-only, what a running guest's model calls have cost since their week started; at or past the
allowance it writes `model_allowance_used_up: true` into their `config.yaml` as the profile's user
(`atlas model-allowance used-up`), and their Atlas makes no more model calls: its work waits, the
app says the allowance is used up with Start a plan, and Slack hears "dana@acme.com used their
free week's $15 Model allowance ($15.02 spent): ..." once for that guest and allowance. Paying
(their Plan's page offers it during the week) or raising the setting past what they spent lifts it
at the next sweep, and held work carries on within a minute
(`docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md`). Free plans given with
`free-plan` and paid Plans have no allowance.

What guests say reaches Esoteria through the builder
(`docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md`). Once a
guest's Atlas is built, the builder tells their profile when their free week started (`atlas
guest-week`, as the profile's user), and again once they pay; Atlas then asks them in a chat of
its own, "Your free week", on day 2 and day 6. At every sweep the builder reads, as root and
read-only, what each running profile's user told Esoteria (Tell us in the app's rail, and a
guest's first reply to each ask) and copies each once into the Accounts store's `feedback` table,
where a guest whose week ended unpaid also lands their one answer to the Plan-ended page's one
question. Each new row goes to the Accounts Slack channel once, on one line and cut to 2,000
characters ("dana@acme.com said, in Tell us: “...”"), marked told only once Slack took it, so a
Slack that can't be reached hears it at a later sweep. At 03:30 UTC each day Slack hears the
guests' report, the one `profilectl guests` prints: each guest's inviter, whether they installed
the app (signed in to it), connected Gmail, came back on day 3 or later and invited anyone, how
their week stands, and, cut short, what they said since the last report. There is no web page for
it: the website has no admin sign-in.

The builder emails the user (Atlas is ready, you've been given Atlas, an invited guest's download
link when they join, a reminder 18 hours later if their free week hasn't started and its end two
days ahead, the user's invite phone page once for each time they ask, an inviter's 3 days, a failed build, room on the server, the deletion warning) from the sender `/etc/atlas/email.json` names (`{"from": "Atlas
<hello@esoteria.ai>", "region": "us-east-1"}`, sent through Amazon SES v2 with the instance's role,
which needs `ses:SendEmail`); without that file it logs what it would have sent. It tells
Esoteria's Slack when Atlas is built, a guest joins through an invite link or uses up their Model allowance, a build fails, an Account locks or comes back, the server
is 80% full and full, Atlas's model can't be called, and the server's disk is over 85% used
(below), once `set-key ACCOUNTS_SLACK_WEBHOOK` has
given it an incoming webhook; without one each message goes to the builder's log
(`journalctl -u atlas-builder`).

Atlas's model can't be called for anyone when its key is missing or refused or its account is out
of credit: each profile's runs then wait for it (`atlas/store/model_holds.py`), and the user reads
only that it's on Atlas's side. At every sweep (each minute) the builder reads, as root and
read-only, each running profile's `model_problem` row, where the engine keeps the cause in the
server's words beside the user's words, and Slack hears once per cause, however many profiles and
runs it holds: "Atlas's model can't be called: DeepSeek's account (key DEEPSEEK_API_KEY) is out of
credit. Work waits for it in 3 profiles (41 runs)." Fix it (top up, or `set-key` the named key),
and once no running profile's work waits on it at two sweeps in a row Slack hears "Atlas's model
can be called again, or no work waits for it any more: ... (it began 25 min ago)."
(`docs/adr/2026-11-04-the-builder-tells-slack-when-the-model-cant-be-called.md`). A Locked
profile's held work isn't counted.

The disk: at the same sweep the builder reads how full the root filesystem is (as `df` counts
it). Over 85% used, where the daily backups and a deploy's database copies are refused, Slack
hears "The server's disk is 91% full (2.6 GB free): ...", again once a day while it stays over
("still 91% full ..., over 85% for 24 h 0 min"), and once when it's back under ("back under 85%
full: 70% (8.8 GB free); it was over for 3 h 10 min"). The CloudWatch alarm
`atlas-server-2-disk-high` watches the same mark, but emails only as it changes state.

A user made before Devices keeps the key their computer was set up with until it is retired.
Once `profilectl list` shows a computer of theirs signed in with its own key (they pressed Sign
in on Signed out, or signed in again), `sudo profilectl retire-shared-key <name>` stops the old
one.

Without an email, for a computer of your own or a test (a Free plan with no end):

```sh
sudo profilectl create <name>   # lowercase letter, then letters, digits, dashes; 26 at most
```

Send the user the printed line for their OS; it writes `~/.atlas/client.json`, which the desktop
reads. The line holds that one computer's Device key, shown once; only its hash is stored. The
profile's own token never leaves the server: the gateway keeps it and presents it on each
Device's behalf.

A lost laptop: `sudo profilectl rotate-token <name>` (every Device and any shared key stop at once;
send the new line). A user leaving: `sudo profilectl delete <name>` takes them out of the gateway first, removes
the Linux user and keeps their data root-only in `/srv/atlas/deleted/<name>-<time>`, their backups
beside it in `<name>-<time>-backups`; `--purge` deletes both instead (copies in S3 expire by the
bucket's lifecycle rule).

## Setting a key

```sh
sudo set-key OPENAI_API_KEY                              # asks for the value, hidden
grep '^DEEPGRAM_API_KEY=' old.env | cut -d= -f2- | sudo set-key DEEPGRAM_API_KEY   # or piped
```

The model's key is the one `config/models.yaml` configures: `DEEPSEEK_API_KEY` for the default
`deepseek-flash`. Keep `OPENAI_API_KEY` set too, so rolling back to gpt-6-luna needs no key.
What is left on DeepSeek's account (an empty one refuses every user's calls with a 402, which the
engine logs as an error): `sudo /opt/atlas/current/.venv/bin/atlas model-balance --floor 20` reads it
with the server's key and says "low" under the floor.

Switching every profile to DeepSeek
(`docs/adr/2026-10-25-deepseek-v4-1-flash-is-the-default-model.md`):
1. Top up DeepSeek's account.
2. Set the key: `sudo set-key DEEPSEEK_API_KEY`.
3. Merge and deploy main.
4. Run `atlas model-balance`.
5. Send one chat per test profile. Its usage rows name `deepseek-flash`.
6. Watch the journal for a day for DeepSeek 400s and 402s:
   `journalctl -u 'atlas-serve@*' -o cat | jq 'select(.message | test("DeepSeek"))'`.

Rolling back: set `llm.model` back to `gpt-6-luna` in `config/models.yaml` and deploy. No key
changes. Work in flight carries on across either switch.

The Vault (the user's saved contact details, `atlas/store/vault.py`) needs `ATLAS_VAULT_KEY`, 32
random bytes in URL-safe base64, set once and never changed: every profile's Vault seals its
entries under a key derived from it, and a different key can't open them. A profile whose Vault
holds entries refuses to save more under a changed key (Settings › Vault says it can't be opened)
until the old key is back, so `set-key ATLAS_VAULT_KEY` refuses a different key while any
profile's Vault holds an entry, naming those profiles. Without it chat offers no Vault tools and Settings ›
Vault says it isn't set up:
`python3 -c 'import base64,secrets;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())' | sudo set-key ATLAS_VAULT_KEY`.
Keep a copy of the key outside the server, as backups of the databases are useless without it.

Web search needs `TAVILY_API_KEY`; without it chat offers no web tools. Piped from a Mac, it
never shows on screen: `printf '%s' '<key>' | ssh atlas-server-2-ssm 'sudo set-key
TAVILY_API_KEY'` (the Session Manager host below, which skips Tailscale's browser check).

Web search's results come from Perplexity with `PERPLEXITY_API_KEY`, and from Tavily without it
(pages and pictures always come from Tavily). A routine's Web watch needs it too; without it a
web watch can't be saved. Every
profile shares the one Perplexity account, whose cap on active monitors counts only a watch in the
middle of its run: `printf '%s' '<key>' | ssh atlas-server-2-ssm 'sudo set-key PERPLEXITY_API_KEY'`.

Jev, which decides which ambient app changes wake Atlas, needs `TYPESAFE_API_KEY`
(`docs/adr/2026-11-01-jev-decides-which-ambient-events-wake-atlas.md`); without it every change
wakes Atlas as before. Each change's words go to TypeSafe, so confirm their data retention before
setting it: `printf '%s' '<key>' | ssh atlas-server-2-ssm 'sudo set-key TYPESAFE_API_KEY'`.

Copying Traces to Esoteria's Langfuse
(`docs/adr/2026-10-17-traces-stay-in-the-profile-and-copy-to-a-private-langfuse.md`, the machine: `infra/langfuse/README.md`) needs `LANGFUSE_PUBLIC_KEY` and
`LANGFUSE_SECRET_KEY` (its project's keys; every profile shares the project, each its own user in
it) and its address in every profile's `config.yaml`: `sudo profilectl langfuse-address
http://<its private address>:3000` keeps it as the server's record (`/etc/atlas/langfuse.json`)
and writes `langfuse: {address: ...}` into every profile, and each profile made later gets it as
it is made (read on every copy, so no restart). Without them, each run's Trace waits in the profile's outbox
and goes once they are set; `atlas trace size` says how many wait. A copy Langfuse refuses as
malformed (400, 422) is set aside, never dropped: `atlas trace outbox list` shows it with what
Langfuse answered, `retry` sends it again and `discard` gives it up (each takes `--id`); every
other refusal (keys, a wrong address, too large, busy) waits and is tried again. A copy whose
request went out and whose answer was lost (a read timeout, a 500, 502 or 504, something not
Langfuse answering 200) is never sent again, since Langfuse would file it twice: `atlas trace size`
counts the copies that may be missing it, and the profile's own Trace keeps all of it. Every span says its
environment (`production` on a server release, `development` elsewhere, `rerun` for a Rerun;
`environment:` in the same section overrides it, in Langfuse's rule: lower-case letters, digits,
`-` and `_`, at most 40, not starting `langfuse`) and its release (the release's commit).

Atlas's own lookups (Stackless: a Sales quote, then companies, people, work emails and US phones
found on Esoteria's Blitz account) need `BLITZ_API_KEY`, and in the profile's `config.yaml`
(`/srv/atlas/profiles/<name>/.atlas/config.yaml`, read on every lookup, so no restart) a price
list (`price_list:`, dated entries of each unit's supplier cost and user price; `atlas/config.py`
shows one) and the profile's Blitz share; without any of them, chat offers neither the quote nor
the lookups. US phones need a Blitz plan with phones (its pay-as-you-go channel has none).

Every profile shares the one Blitz key, so give each its share, the shares together within the
plan (Start: 10 requests a second each endpoint, 200,000 records a month; Scale: 25 and 5,000,000):

```yaml
blitz_share:
  requests_a_second: 1       # a fraction for less than one: 0.5 is one request each 2 seconds
  records_a_month: 20000     # in a calendar month, UTC
```

There is no default share: a profile without one never draws on the key. Atlas counts every
request of a profile against its rate, whichever endpoint, so the shares' sum never passes any
endpoint's limit. It counts the records each lookup used this calendar month; a quote that could
use more than the share has left, once the profile's paid quotes keep what they may still use,
holds Pay back, and lookups stop at the share. If Blitz still answers 429, Atlas waits as long as
it says (`Retry-After`, else Blitz's 60 seconds) and asks again, charging nothing. A 402 (the
key's records used up for Blitz's cycle) pauses that profile's lookups for an hour, then the next
lookup asks again: raise the plan or lower the shares. Blitz's cycle need not start with the
calendar month, so leave room under the plan's allowance.

Atlas mailboxes (ready-now, pre-warmed mailboxes Atlas buys for a user's Stackless campaigns, in
the user's name, for the months the user pays) need, on top of the lookups, two more units in the
profile's price list, a mailbox a month and a domain a year:

```yaml
price_list:
  instantly_mailbox_month:
    - dated: 2026-10-16
      supplier_cost_usd: 10
      rep_price_usd: 10
  instantly_domain_year:
    - dated: 2026-10-16
      supplier_cost_usd: 15
      rep_price_usd: 15
```

and the profile's own Instantly workspace in Esoteria's Instantly account (on its Outreach plan,
with a default payment method: Instantly charges each order to it). Make the workspace by hand in
Instantly (`<user name> · Atlas`), make an API key there with all scopes (orders need
`dfy_email_account_orders:create`, ending them `dfy_email_account_orders:delete`, renaming a
mailbox `accounts:update`), then give it to the profile:

```sh
sudo profilectl instantly-workspace <name>     # asks for the key, hidden; or pipe it in
```

which runs `atlas instantly-workspace set` as the profile's user: the key is tested with one read
of the workspace, then kept as the profile's Atlas-supplied Instantly connection, apart from any
Instantly the user connects, never listed on the user's Connectors and never theirs to remove.
Running it again with a new key for the same workspace replaces the key at any time. Running it
with another workspace's key is refused (exit 2, saying how many Atlas mailboxes the current one
holds and when the last ends) while Atlas mailboxes bought in the current workspace haven't ended,
or an order there isn't settled: Atlas reaches only the workspace it holds, so it could never end
them in the old one and Instantly would bill them on. Wait until they end (or the user lets them
end unrenewed), then set the new workspace. Without
the workspace or the two prices, a quote offers no Atlas mailboxes. A quote's mailbox lines are
Instantly's own free price check of the exact order, never the list's prices: the list's user price
less its supplier cost is the markup added (none while Stackless is tested), and a change to
either unit makes a waiting quote stale.

Instantly bills Esoteria for each ordered mailbox every month until it is cancelled; it has no
way to price or renew mailboxes it has sold. So a user renewing their Atlas mailboxes (a renewal
quote Atlas posts in their chat a week before the end) asks nothing of Instantly: the user pays
the months from their Atlas balance at the price list's prices (a domain year too when the months
reach into one), and the mailboxes simply stay. At an end the user didn't renew, Atlas pauses the
campaigns sending from them and cancels them in the workspace, which deletes their mail in
Instantly's Unibox for good (the replies Atlas already brought in stay in Atlas); a mailbox shows
ended only once Instantly's cancel answers it cancelled or no longer lists it, and a cancel that
fails or leaves some ordered is tried again for those, backing off up to six hours, never asked
twice for one that went.

Names are upper snake case; values are one line of key characters. Each provider users can connect
needs its OAuth client's two keys, and Settings offers only the providers whose keys are set:
`GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`, `MS_OAUTH_CLIENT_ID` and
`MS_OAUTH_CLIENT_SECRET`, `SLACK_OAUTH_CLIENT_ID` and `SLACK_OAUTH_CLIENT_SECRET`,
`ATLAS_HUBSPOT_CLIENT_ID` and `ATLAS_HUBSPOT_CLIENT_SECRET` (Esoteria's HubSpot public app, old
Atlas's names; registered in rolodex ticket 19, with the scopes in
`atlas.integrations.hubspot.HUBSPOT_SCOPES` as required scopes and
`atlas.integrations.hubspot_scopes.OPTIONAL_SALES_SCOPES` as optional scopes, with the gateway's
sign-in return as its redirect
URL), `ATLAS_SALESFORCE_CLIENT_ID` and `ATLAS_SALESFORCE_CLIENT_SECRET` (the consumer key and
secret of Esoteria's Salesforce connected app, named as HubSpot's are since old Atlas kept a
per-org app instead; registered in ticket 19 with PKCE required, the scopes in
`atlas.integrations.salesforce.SALESFORCE_SCOPES`, refresh tokens valid until revoked, and the
gateway's sign-in return as its callback URL), `ATLAS_PIPEDRIVE_CLIENT_ID` and
`ATLAS_PIPEDRIVE_CLIENT_SECRET` (Esoteria's Pipedrive app in Pipedrive's Developer Hub, old Atlas's
names; registered in ticket 19, with the scopes in `atlas.integrations.pipedrive.PIPEDRIVE_SCOPES`
set on the app itself, as Pipedrive takes none in the sign-in's link, and the gateway's sign-in
return as its callback URL),
`ATLAS_COPPER_CLIENT_ID` and `ATLAS_COPPER_CLIENT_SECRET` (Esoteria's Copper app, registered by
emailing partners@copper.com with the app's name, what it does and the gateway's sign-in return
as its https callback URL; its one scope, `developer/v1/all`, is in the apps table's Copper entry;
until both are set Copper's tile is unavailable),
`ATLAS_ASANA_CLIENT_ID` and `ATLAS_ASANA_CLIENT_SECRET` (Esoteria's Asana MCP app: in
app.asana.com/0/my-apps, Create new app, type MCP app; its Redirect URL the gateway's sign-in
return, `https://<public host>/oauth/callback`, exactly, one per host; Manage distribution, Any
workspace; Asana's MCP server registers no clients, so until both are set Asana's tile is
unavailable),
`ATLAS_DROPBOX_CLIENT_ID` and `ATLAS_DROPBOX_CLIENT_SECRET` (the app key and secret of Esoteria's
app in Dropbox's App Console: Scoped access, Full Dropbox, the scopes in the apps table's Dropbox
entry, its Redirect URI the gateway's sign-in return; Dropbox's MCP server registers only the
clients it trusts, so until both are set Dropbox's tile is unavailable; in development status the
app links 500 users at most, and Dropbox's production review is needed past 50),
`ATLAS_XERO_CLIENT_ID` and `ATLAS_XERO_CLIENT_SECRET` (Esoteria's Xero app in Xero's developer
portal, a Web app, its redirect URI the gateway's sign-in return; until both are set Xero's tile
is unavailable; its free plan connects 5 organisations at most),
`ATLAS_CANVA_CLIENT_ID` and `ATLAS_CANVA_CLIENT_SECRET` (Esoteria's app in Canva's Developer
Portal, Canva MCP turned on, the scopes in the apps table's Canva entry each set, its redirect URL
the gateway's sign-in return; Canva's sign-in server registers no clients, so until both are set
Canva's tile is unavailable),
`NOTION_OAUTH_CLIENT_ID` and `NOTION_OAUTH_CLIENT_SECRET`
([Notion setup](../../docs/specs/2026-10-11-notion-and-obsidian.md)),
`GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET` and `GITHUB_APP_WEBHOOK_SECRET` (Esoteria's
GitHub App;
the webhook secret is the one set in the App's Webhook settings, and without it GitHub tells Atlas
nothing, below; the App's Administration permission, read and write, is what lets a greenfield
coding job's private Repository be made on the user's account, and without it that job's work
stays on the cloud computer). The previous file is kept as
`keys.env.prev` (root, 0600). Never edit `keys.env` by hand (old Atlas once wrote a shell command
into a key that way).

After changing HubSpot or Pipedrive's registered sales scopes, users reconnect to grant them;
existing tokens keep existing access, and optional HubSpot features depend on the vendor plan.
Vendor sales write scopes can also grant deletion, but Atlas still refuses permanent deletion,
administration, credential access and purchasing at dispatch. Apollo requests its approved
sales scopes on new consent and replaces a legacy registration on reconnect. See
`docs/specs/2026-10-16-connected-sales-api-capabilities.md` for the current access boundary.

## Deploying

Before a release whose change reaches what Atlas says or does, Rerun the test sets on the server
with the release you are about to deploy unpacked beside the live one, and read what changed:

```sh
sudo /opt/atlas/releases/<new commit>/.venv/bin/atlas rerun --set <test set> \
  --rep <name> --name "release <new commit>" # allow-word: rep
```

Each saved run (`atlas trace save <run> --set <test set> --rep <name>`, <!-- allow-word: rep --> from a run that went
wrong or right) runs again whole on a throwaway copy of its profile, tools answered from its
Trace, and says whether it answered the same, differently, or went another way; the results are
an experiment of that name in Langfuse. A run that now goes another way is the first thing to
read. Test sets live only in Langfuse, never in the repository: they name real users' runs.

```sh
scripts/deploy <ssh-host>     # from a clean tree on your Mac, e.g. over Tailscale
```

It refuses a commit that isn't on `origin/main`, builds a release of the committed tree
(`scripts/release.py`, stamped with the commit), copies it over and runs the release's own
`provision-ec2.sh update` as a transient systemd unit, `atlas-deploy-<UTC time>` (`systemd-run
--wait --collect`): a dropped SSH session or Ctrl-C stops only the output following along, never
the update, and `journalctl -u atlas-deploy-<UTC time>` shows all of it. The update's steps: make
any accounts and directories a release added since the server was installed, unpack into `/opt/atlas/releases/<commit>`,
build its environment, point `current` at it, refresh units and
the Caddy config, migrate every profile's database (`profilectl migrate --copy-for <release>`:
each first copied beside itself as `atlas.db.pre-<release>`, below), restart the gateway and
every profile's API and worker (`profilectl restart`, which enables them first, stops them
together, then starts each profile and waits for its API to answer before starting the next.
Cold skill scans therefore don't compete during startup. Each engine stopping lets its runs
finish the step they are on, up to a minute, and the next one carries on from there:
`atlas/api/engine_stop.py`. A failed start is reported after every profile has been tried), then the smoke
check (the door, every profile running, an unknown token refused, and the conformance suite's
read-only checks, among them that each profile's worker has the key of the API its configured model runs on, `atlas model-ready`, since
without it every run would wait on the model). If any of that fails, every database copied in this
deploy is put back (`profilectl restore-databases`), then the previous release goes back live and
the failed one is removed. The last three releases that went live are kept
(`/opt/atlas/releases/.history`); Units pin their executable to the immutable release, and conformance checks the actual running
PID uses that release. `cat /opt/atlas/current/RELEASE` says which release is selected; authenticated
profile `/health` also reports its running `build`, and each of the engine's background loops
(`loops`: running, restarting after a failure, or stalled), `ok` false while one isn't running; it
answers 200 either way, so an alarm on it reads the body
(`docs/adr/2026-10-26-background-work-keeps-going-or-says-it-stopped.md`). Desktop releases are independent; see
[desktop updates and releases](../../docs/specs/2026-10-10-desktop-updates-and-releases.md).

**The copy before migrating**
(`docs/adr/2026-10-25-a-deploy-copies-each-database-before-migrating.md`). Each profile's
database is copied with SQLite's backup API while its engine still runs (a file copy of a WAL
database would be torn), checked with `PRAGMA integrity_check`, and kept beside it, owned as it
is. That copy and the live release's stay, so a deploy that fails still leaves the live release
able to roll back; any older copy goes once the new one is taken, or first when it is what leaves
no room for the new one. The live release's copy never goes to make room: a copy that would still
leave less than 15% of the disk free is refused, and with it the migration, so the deploy stops
before anything changed. A migration that fails stops
that profile, puts its copy back, says so, and stops the deploy, which then puts back the copies
it took of the profiles migrated before and the previous release. What a failed release's engines
wrote in the minutes it ran is lost with them: an older release never runs on a schema it doesn't
know.

Rolling back by hand: `sudo /opt/atlas/current/infra/server/provision-ec2.sh rollback` goes back
to the last other release that went live; `rollback <commit>` picks a kept one (12 characters, as
`ls /opt/atlas/releases` shows). That keeps every database as it is, which is right while the
releases between only added to the schema (CODING_STANDARDS.md: migrations expand, then contract).
When a release since rebuilt or dropped what the older one reads, roll back one step with its
databases:

```sh
sudo /opt/atlas/current/infra/server/provision-ec2.sh rollback --restore-databases
```

It puts back each profile's `atlas.db.pre-<live release>` (the database as the release before
left it) and then that release; it refuses any other target, since only that release ran on
those copies. Everything users wrote since the live release was deployed is lost, so take a
backup first (`sudo profile-backup daily`) to recover from by hand.

**Giving a database's space back**
(`docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md`). Each engine deletes
Atlas's own work 30 days after it finished, and a database made with incremental auto-vacuum
hands the freed pages back to the disk as it goes. One made before that only reuses them: it stops
growing but never shrinks. `sudo profilectl compact <name>` rebuilds it once with incremental
auto-vacuum on (`atlas compact`: `VACUUM INTO` a checked copy that then takes its place), stopping
the profile's API and worker for the minute or two it takes and starting them again. The copy
needs free disk about the size of what the database still holds; without it, or while anything
still has the database open, nothing changes. Run it after the first deploy carrying the expiry
has had a few hours to delete the backlog, so the copy is small.

**Resetting a test profile.** A profile handed to one tester after another (`jordanatlas`) is
reset in one command, which only `profilectl list`'s Account email for it lets through, in any
case:

```sh
sudo profilectl reset jordanatlas --email jordan@example.com --next-tester
```

With the email right and room on the disk for a backup (else nothing changes), it stops every
unit of the profile (a worker restarting after a crash too; if stopping fails, nothing changes
and any unit it stopped starts again), backs it up into
`/var/backups/atlas/profiles/<name>/resets/<UTC time>/` (the daily backup's contents, and the
files Atlas made, the files sent in chats and the results chats saved, which a daily backup
leaves out; the daily round never prunes this folder, so a reset never pushes out a day's backup,
and deleting the profile takes it with the rest; remove old ones by hand), then runs, as the
profile's user, `atlas forget-everything` (the Forget everything the app's button runs, through
the profile's own providers and cloud computer, through `systemd-run` with the key file's keys,
the profile's slice and its API unit's sandbox, as its units get them) and `atlas compact`, and
starts again the units that were running or restarting, whichever step fails. It prints the
chats, briefs and files Atlas made before and after (every kept file, listed in Documents or
not), and the backup. `atlas forget-everything` refuses while anything else has the database
open, so it never runs beside the live app. Running the command again ends the same, with one
more backup. Every failure says what was done, what wasn't and what to run next, and names the
backup; a failure to start the units again after a reset that worked says it is reset and
whether its last tester is signed out.

With `--next-tester`, for the profile's next tester, Atlas's own past work and every brief and
file it made go too, so Home, Needs you, What Atlas did and Documents show nothing of the old
world: every session (background runs, Atlas's own checks, briefs, page asks) with its cards,
Findings and results, the routines' run history, every published file, Doc and Canvas, and the
drafts Atlas saved and invites it sent (the drafts stay in the mailbox, the events on the
calendar). What stays is listed once, in the first lines of
`atlas/store/forget_for_next_tester.py`. After it, brief delivery writes today's morning brief
afresh while its window is open, an upcoming meeting's brief as usual, and each routine runs at
its next time. Right after the Forget everything, with the units still stopped, the last
tester's computers are signed out as `rotate-token` signs them out (a new profile token, every
Device and any shared key stopped), so no failure after it (compacting, starting the units, the
API answering) leaves them signed in to the wiped profile. Once the units run again it waits
until the API answers with the new token, then prints one new Device's line for the next tester,
or with `--json` its key, the server's address and the backup as the only JSON on stdout (the
steps' reports go to stderr). A profile that was stopped before the reset is signed out the same
way and stays stopped, with no wait; its new line works once it is started. If signing out
fails, the error names the part that failed (the profile's token, the gateway's, or its Devices
and shared key) and the backup, and `profilectl rotate-token <name>` finishes it; `rotate-token`
waits for the API only when it runs. A plain reset signs nobody out. A mistaken reset is undone
with `profile-backup restore <backup> --profile <name>`, which puts back the database, the
memory, the Rolodex and the files the reset's backup carries, and moves aside those folders'
newer files, even a folder the backup has none of; the computers signed out stay signed out.

## Backups

`atlas-profile-backups.timer` runs `profile-backup daily` at 02:15 UTC (up to 15 minutes later;
a missed run runs at boot). For each profile it takes a backup into
`/var/backups/atlas/profiles/<name>/<UTC time>/`: the database through SQLite's backup API, checked
whole and gzipped (`atlas.db.gz`); `config.yaml`, `memories/` and the Rolodex
(`files.tar.gz`); and `manifest.json`, the profile's name, each table's rows and each file's
SHA-256. A database (or a `-wal`, `-shm` or `-journal` beside it) that isn't a regular file is
refused, never followed: root takes the copy, and a profile's user could link it to another
profile's database. Credentials,
saved results and recordings stay out: after a restore from S3 onto a new server, the user
connects their apps again. A backup's folder takes its name only once complete. Each profile keeps
the newest seven here, or two once S3 is on (S3 then holds the history: today's and yesterday's
here let a restore skip the download, and leave one whole copy while the next is taken); `keep`
in `/etc/atlas/backups.json` sets another number. Before each backup, whether it then works or
not, the unfinished folders a refused or cut-short one left go, and so do the complete ones past
one less than that number, never the newest; after it, those past the number. So a day that
fails never leaves more on the disk than a day that works. One profile failing (a damaged
database, a full disk) doesn't stop the others; the unit fails and the journal says which
(`journalctl -u atlas-profile-backups`).

Disk: the server's 100 GB disk holds the releases, the profiles and these. Copies and backups never
leave less than 15% of the disk free (the disk alarm sounds at 85% used, and the builder tells
Slack, below). Each profile costs about two uncompressed database copies (the pre-release copies) and
seven gzipped backups, two with S3; check `du -sh /srv/atlas/profiles/*/.atlas/atlas.db
/var/backups/atlas` before raising `keep` or adding users, and turn S3 on or grow the disk
rather than lowering the 15%.

Off the server: with a bucket, each backup also goes to
`s3://<bucket>/<prefix><name>/<UTC time>/` (prefix `atlas-profiles/` by default), its manifest
last, encrypted with KMS (`kms_key_id`, else the bucket's AWS-managed key), using the instance
role. Without `/etc/atlas/backups.json` backups stay on this disk only, and a lost disk loses
them. Setting S3 up, once, with an admin on the AWS account (nothing in this repository makes
these):

1. A private bucket in the server's region (us-east-2) with Block Public Access on, versioning on,
   and a lifecycle rule expiring objects (30 days, say): nothing on the server deletes from it.
2. Give the server's role, `atlas-server-2` (its instance profile), an inline policy allowing
   `s3:PutObject` and `s3:AbortMultipartUpload` on `arn:aws:s3:::<bucket>/atlas-profiles/*`
   (a database over 8 MB goes up in parts), and, when `kms_key_id` names a key of your own,
   `kms:GenerateDataKey` and `kms:Decrypt` on that key (a multipart upload needs both); the
   AWS-managed `aws/s3` key needs no grant.
3. Write `/etc/atlas/backups.json` (root, 0600). Every field but `bucket` is optional:

   ```json
   {"bucket": "<bucket>", "region": "us-east-2", "prefix": "atlas-profiles/",
    "kms_key_id": "alias/<key>", "keep": 2}
   ```

   Then `sudo systemctl start atlas-profile-backups`, and check the journal and the bucket: each
   profile's newest backup there with its `manifest.json`, and two left in
   `/var/backups/atlas/profiles/<name>/`.

Restoring:

```sh
sudo profile-backup list sam                                   # sam's backups, oldest first
sudo profile-backup restore /var/backups/atlas/profiles/sam/<time> --into /root/drill   # a drill
sudo profile-backup restore /var/backups/atlas/profiles/sam/<time> --profile sam        # for real
```

Both put the backup down in a fresh folder and check it against its manifest (integrity, each
table's rows, each file's hash) before anything else. `--profile` then stops the profile, moves its
database and backed-up files aside into `/srv/atlas/profiles/<name>/before-restore-<time>/`, moves
the backup's in, and starts the profile again if it was running; remove the folder aside once the
restore is good. Another profile's backup is refused with nothing touched: the manifest names
whose it is (one taken before manifests did is known by the folder it is in). A backup from S3: copy its folder down (`aws s3 cp --recursive`) and restore it
the same way. The conformance checks run by hand restore the newest backup into a scratch folder
and check it independently (`conformance/restore_drill.py`), and CI's `--create` run restores a
stopped test profile's backup and matches it against the profile. A deploy's smoke check
(`--expected-release`) leaves the drill out, so a bad backup on disk never rolls a deploy back.

## A new server on AWS

What `atlas-server-2` was built with (us-east-2), so it can be built again:

| Piece | Value |
|---|---|
| Instance | m7g.large, Ubuntu 24.04 arm64 (`/aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id`), IMDSv2 only, termination protection |
| Disk | 30 GB gp3, encrypted, tagged `atlas-backup=daily` |
| Security group | `atlas-server-2-sg`: 80 and 443 from anywhere, nothing else (no SSH) |
| IAM | instance profile `atlas-server-2`: `AmazonSSMManagedInstanceCore`, `CloudWatchAgentServerPolicy` |
| Key pair | `atlas-server-2`, private half in `~/.ssh/atlas-server-2.pem` on the admin's Mac, used for SSH over Session Manager |
| Address | Elastic IP 18.224.92.251; `atlas.esoteria.ai` points at it (DNS at the registrar, not Route53) |
| Backups | The disk carries the tag `atlas-backup=daily`, which the account's Data Lifecycle Manager policy `policy-052e6b98e45586dd2` snapshots daily at 21:30 UTC, 7 kept (made by hand; in error until 2026-11-16, when the `Name` tag it added, which every volume it copies tags from already has, became `atlas-snapshot`). Check its state before counting on it: `aws dlm get-lifecycle-policy --policy-id policy-052e6b98e45586dd2`. Profiles are backed up by `atlas-profile-backups.timer` (Backups) |
| Alarms (SNS `atlas-server-alerts`) | `atlas-server-2-memory-low` (under 1 GiB available, 5 min), `atlas-server-2-disk-high` (over 85%), `atlas-server-2-silent` (no data for 10 min counts as breaching); on the runs (`atlas/proactive/run_metrics.py`, StatsD to the agent on `127.0.0.1:8125`, aggregated over every profile by `InstanceId`): `atlas-server-2-a-rep-failing` (`atlas.failing_in_a_row` Maximum ≥ 3 over 5 min: one user's newest runs keep failing), `atlas-server-2-runs-failing` (`atlas.runs_failing` Sum ≥ 10 over 15 min); for both, a run is failing when it ended failed or crashed, raised a model error or got a thumbs-down, never for a tool error the model recovered from (`atlas trace list --failed` still lists those); `atlas-server-2-spend-high` (`atlas.spend_cents` Sum ≥ 2000 over an hour); on the copies to Langfuse: `atlas-server-2-langfuse-behind` (`atlas.langfuse_oldest_waiting_seconds` Maximum ≥ 3600 over 5 min: a profile's oldest copy has waited over an hour), `atlas-server-2-langfuse-refused` (`atlas.langfuse_refused` Maximum ≥ 1 over 5 min: Langfuse refused a copy, `atlas trace outbox list`), `atlas-server-2-langfuse-maybe-missing` (`atlas.langfuse_maybe_missing` Sum ≥ 1 over 15 min: a copy went out and its answer was lost, so it is never sent again and Langfuse may be missing it, `atlas trace size`; the profile's Trace is whole); on the apps' notices (`store.notices`): `atlas-server-2-gmail-silent` (`atlas.notice_silence_seconds.gmail` Minimum ≥ 14400 over 5 min: no profile connected to Gmail has heard from it in 4 hours, so its route is likely broken), the same for `microsoft` (14400), `slack` (86400) and `linear` (259200), and `atlas-server-2-<provider>-refusing` (`atlas.notices_refused.<provider>` Sum ≥ 20 over 15 min: a broken signature, a rotated secret or a misrouted door; `atlas trace why --source`); `atlas-server-2-gap-unrecovered` (`atlas.gaps_unrecovered` Sum ≥ 1 over 15 min: a reader couldn't read a span of a source's changes and didn't fully recover it); `atlas-server-2-sources-unread` (`atlas.sources_unread` Maximum ≥ 1 over 5 min: a profile's Gmail or Google Calendar hasn't been read successfully for an hour, its read anyway included; the engine logs one ERROR naming the product as it begins, `api/quiet_sources.py`); missing data is not breaching | <!-- allow-word: rep -->

Getting in: Tailscale SSH on the **esoteria.ai** tailnet (where old Atlas's server lived too):
`ssh ubuntu@atlas-server-2.tailc0f037.ts.net`, with the Mac's Tailscale switched to esoteria.ai.
On a new server, `sudo tailscale up --ssh --hostname atlas-server-2` prints the login link; pick
esoteria.ai. Until then, or if Tailscale is down: AWS Run Command (`aws ssm send-command`), or SSH
over Session Manager (needs the `session-manager-plugin` on the Mac) with this in `~/.ssh/config`:

```
Host atlas-server-2-ssm
  HostName <instance id>
  User ubuntu
  IdentityFile ~/.ssh/atlas-server-2.pem
  ProxyCommand aws ssm start-session --region us-east-2 --target %h --document-name AWS-StartSSHSession --parameters portNumber=%p
```

Setting it up: `scripts/deploy` can't install, so copy a release over and run
`sudo provision-ec2.sh install --domain atlas.esoteria.ai <release>` from inside it; after that,
`scripts/deploy ubuntu@atlas-server-2.tailc0f037.ts.net` ships releases.

`atlas.spend_cents` is every traced call's cost (`trace_calls.cost_usd`): the model's calls, and
the pictures and voice memo speech `store.paid_calls` records beside them. Deepgram's listening
(dictation, Compose presses, meetings) has no price in the engine, so it isn't in it; each
session's log line (`Deepgram dictation take …`, `Deepgram meeting …`) carries its length
instead.

The run alarms, made once (the agent's StatsD metrics appear in `Esoteria/Atlas` a minute after
the first worker look, each named with `_` where the worker's line has `.`: `atlas.spend_cents`
is `atlas_spend_cents` there; an alarm on a name that isn't there never sounds). The first fifteen
were made on 2026-11-16; `langfuse-maybe-missing` and `sources-unread` come with the release that
counts what each watches:

```sh
alarms=("a-rep-failing atlas_failing_in_a_row Maximum 300 3") # its name since made; allow-word: rep
for alarm in "${alarms[@]}" \
             "runs-failing atlas_runs_failing Sum 900 10" \
             "spend-high atlas_spend_cents Sum 3600 2000" \
             "langfuse-behind atlas_langfuse_oldest_waiting_seconds Maximum 300 3600" \
             "langfuse-refused atlas_langfuse_refused Maximum 300 1" \
             "langfuse-maybe-missing atlas_langfuse_maybe_missing Sum 900 1" \
             "gmail-silent atlas_notice_silence_seconds_gmail Minimum 300 14400" \
             "microsoft-silent atlas_notice_silence_seconds_microsoft Minimum 300 14400" \
             "slack-silent atlas_notice_silence_seconds_slack Minimum 300 86400" \
             "linear-silent atlas_notice_silence_seconds_linear Minimum 300 259200" \
             "google-refusing atlas_notices_refused_google Sum 900 20" \
             "microsoft-refusing atlas_notices_refused_microsoft Sum 900 20" \
             "slack-refusing atlas_notices_refused_slack Sum 900 20" \
             "linear-refusing atlas_notices_refused_linear Sum 900 20" \
             "webhook-refusing atlas_notices_refused_webhook Sum 900 20" \
             "gap-unrecovered atlas_gaps_unrecovered Sum 900 1" \
             "sources-unread atlas_sources_unread Maximum 300 1"; do
  set -- $alarm
  aws cloudwatch put-metric-alarm --region us-east-2 --alarm-name "atlas-server-2-$1" \
    --namespace Esoteria/Atlas --metric-name "$2" --statistic "$3" --period "$4" \
    --threshold "$5" --comparison-operator GreaterThanOrEqualToThreshold --evaluation-periods 1 \
    --dimensions Name=InstanceId,Value=<instance id> --treat-missing-data notBreaching \
    --alarm-actions <atlas-server-alerts topic ARN>
done
```

## Checking the server

CI first puts the runner's upstream nameservers behind systemd-resolved's 127.0.0.53 stub,
matching the server. `ci_dns.py` captures those upstreams before installing resolved can replace
`/etc/resolv.conf`, including runners whose DNS listens at 127.0.0.100. The gateway's network
restrictions still allow only the 127.0.0.53 stub among this machine's own addresses.

`sudo python3 /opt/atlas/current/infra/server/conformance/run.py` runs the read-only checks,
including that each profile's API and worker ping systemd's watchdog from inside their sandbox, that each worker runs as the profile, sees only its own home, has run the
Rolodex's reading and has its model's key (`atlas model-ready`, as the profile's user with its
worker's environment; on the real server only, as CI's, set up with `--ci`, has no model key). Route broker smoke checks reject an untrusted caller and a profile naming
another profile. The ownership claim test runs only with `--create` on fresh CI profiles, checks
that registration succeeded, and removes only its unique conformance connection.

Every engine line in the journal is one JSON object (`atlas/log_lines.py`): `at`, `level`,
`logger`, `message`, `profile`, and inside an agent run its `run` and `session`, so
`journalctl -u atlas-serve@<name> -o cat | jq 'select(.run == "<id>")'` pulls one run's lines.
Lines are INFO and above, but the HTTP clients' (`httpx`, `httpx2`, `httpcore`, `httpcore2`) only
WARNING and above: at INFO they wrote one line per request, most of the log. The journal is the
only copy (capped at 2 GB and 90 days); journald doesn't forward to rsyslog, so `/var/log/syslog`
no longer holds every line again. A
profile's runs and their Traces (`atlas/trace_command.py`), read in place and never changed, as
root since each home is the profile's own: `sudo /opt/atlas/current/.venv/bin/atlas trace list
--all` (every user, newest first; `--rep <name>`, <!-- allow-word: rep --> `--failed`, `--since 24h`, `--trigger`, `--jobs`),
and from a bug report to its run in one command: `trace list --rep <name>` <!-- allow-word: rep -->
`--since 2026-11-10T14:00 --until 2026-11-10T16:00` (that window's runs, oldest first; the times
are UTC unless an offset is written, such as 2026-11-10T16:00+02:00, so a bug report's local time
can be pasted with its offset), adding `--grep <words>` for the runs whose Trace holds them in any
case (what the user wrote during the run, what the model answered and called, tool calls'
arguments and results; with `--jobs`, job runs' and side calls' too), or `--session <id>` for one
chat's runs, its first 8 characters enough (`trace timeline` takes `--until` too);
`trace show <run> --rep <name>` <!-- allow-word: rep --> (every model call as sent, each tool call), `trace timeline --rep` <!-- allow-word: rep -->
`<name> --since 2026-10-09` (runs, job runs and cards in time order), `trace export <run> --rep` <!-- allow-word: rep -->
`<name>` (JSON) and `trace size --all`. Why a change got no card: `atlas trace why --rep <name>` <!-- allow-word: rep -->
`--from <sender>` (or `--subject`, `--text`, `--issue`, `--file`, `--source`); a day of a user's
proactivity in order: `atlas trace proactive --rep <name> [--since 24h] [--source]`. `atlas rerun <run> --call <n> --rep <name>` <!-- allow-word: rep -->
[--instructions <file>]` sends one recorded model call again (a picture left out, said so) with
the `OPENAI_API_KEY` of whoever runs it, and prints both answers; it writes nothing to the profile.
Without `--call` it reruns the whole run on a throwaway copy, every tool answered from the Trace,
and stops where the run asks for something the Trace never recorded. A run of Atlas's own work
keeps what it began from 7 days after it ended (as long as its work when it failed, was flagged
or was saved in a test set), so after that only `--call` reruns it.

**A profile that can't reach out restarts**
(`docs/adr/2026-11-25-an-atlas-that-cant-reach-out-restarts.md`). Each profile's API and worker
run under systemd's watchdog (`WatchdogSec=5min`) and ping it from a check every minute that
fetches Google's certificates through the providers' shared client
(`atlas/integrations/outbound_watchdog.py`). When that fails, the check tries a fresh connection
of its own: if that gets through, only this process is stuck, and after five minutes the check
logs an ERROR (`outbound requests to <host> have failed for <n> s`, with the step that failed), writes every thread's stack and what
every task awaits to the journal, and has systemd restart the unit. If the fresh connection fails
too, the server's own network is down for every profile and a restart wouldn't help, so the check
goes on pinging, for two hours and up to ten minutes more, each profile its own. An engine whose event loop stops answering misses its pings
and systemd aborts it after five minutes, `faulthandler` writing every thread's stack first. Find
them with `journalctl -u 'atlas-*@<name>' | grep -A400 'outbound requests to .* have failed'`, or
`grep -A100 'Fatal Python error'`; `systemctl show -p NRestarts atlas-serve@<name>` counts the
restarts. The settings are the profile's `outbound_check:` (`docs/guides/engine/config.md`).

A profile's jobs: `journalctl -u atlas-worker@<name>` has a line per run (`job <id> ok:
{…counts}`, a failure with its traceback, a run cut off because its worker stopped, ran past
the longest a run of its kind may take, or lost its job to another worker; a run still going
keeps its job, its lease renewed, until then). The profile's
database keeps every run in `job_runs` (started, finished, status, counts, error), and each job's
failure streak and last error in `jobs`; a failing job waits twice as long after each failure in a
row, up to six hours.

The daily health check (`scripts/health/`) reads the server as `atlas-health`, a login that can
change nothing: it reads every unit's logs (the `systemd-journal` group) and what any account
sees, and as root only `profilectl list`, `du -sm` under the profiles, `atlas trace list` and
`atlas model-balance` (`/etc/sudoers.d/atlas-health`); each profile's home and the key file stay
closed to it. `provision-ec2.sh install` makes it; `sudo health-login.sh '<ssh public key>'`
from a release's `infra/server/` lets a Mac's key sign in, and on the Mac `Host atlas-health` is
the `atlas-server-2-ssm` entry above with `User atlas-health` and that key. Removing it:
`sudo userdel -r atlas-health && sudo rm /etc/sudoers.d/atlas-health`.

Reference: old Atlas `infra/server/` and `docs/SERVER-DEPLOYMENT.md` (`docs/old-atlas.md`).

## Meeting audio uploads

Caddy allows 400 MiB (about nine and a half hours at the 96 kbps both desktops record) and a
30-minute body transfer only for `/recordings/*/audio`; other bodies remain limited to 64 MB. The
profile refuses a body past the same 400 MiB (`atlas/api/recordings.py`). The authenticated gateway
streams this request to the user's profile with an extended write timeout, and the profile verifies
the registration's checksum before durable acknowledgement. Deploy the updated Caddyfile with this
feature. Deepgram batch transcription uses `DEEPGRAM_API_KEY` from the key file; failed transcripts
retain audio for an explicit retry. A recording the user sends in chat (up to 200 MB, over the chat
socket in 1 MiB chunks, never this route) is heard with the same key, which the profile reads as it
starts: restart it after setting the key, or audio reads say Atlas can't listen to audio here.

The root machine broker runs as `atlas-machines.service`. The API and Rolodex worker
remain enabled together; cloud task recovery/routines run in the API.
The server role permissions are in `cloud-computers-iam-policy.json`.

Install/update prepares LibreOffice Writer/Calc/Impress, Poppler and fonts for native files,
and ffmpeg, which cuts a long video into the parts the watchVideo Subagent watches.
The conformance suite creates and renders genuine PDF/DOCX/XLSX/PPTX and DOC/XLS/PPT files,
checks cached formula results and bundled skill availability inside each profile sandbox; a
profile that doesn't answer on its socket fails that check at once instead of waiting out each
conversion, and a socket that never answered isn't waited on again in the same run.
## Instant notices: the route broker

Apps tell Atlas of a change the moment it happens; Atlas never checks an app on a timer. The
nine apps that tell Atlas are Gmail, Google Calendar, Google Drive, Outlook mail and calendar,
OneDrive/SharePoint, Teams, Slack, Linear and GitHub. When a user connects one, their profile asks the
route broker (`atlas routes`, `atlas-routes.service`, root) to route its notices, and no admin
does anything for that user
(`docs/adr/2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md`):

```
profile ──/run/atlas-routes/broker.sock (route this, here's my sign-in)──▶ route broker
                                                     │ asks the vendor whose sign-in it is
                                                     ▼
                                   /etc/atlas/gateway-registry.json ──▶ gateway
```

- **Who may ask.** The kernel names the asking profile; it routes only its own random routes (a
  Google channel, a Graph subscription) and, behind a shared door, only an account the vendor
  confirmed is its own with the profile's sign-in. An account another profile holds stays theirs;
  disconnecting forgets the connection's routes, and profile deletion every entry of the profile.
- **Shared doors.** Gmail (one Pub/Sub push subscription), Slack (the app's one Events URL),
  Linear (the app's webhook) and GitHub (the GitHub App's webhook) post every user's notices to
  one address. The gateway sends each to the profile whose verified mailbox, member, organization
  or GitHub App installation it names, at that profile's own route; the profile verifies it. A notice naming an account nobody routes reaches nobody.

Set up once, by an admin, in `/etc/atlas/routes.json` (root), then
`sudo systemctl restart atlas-routes`:

```json
{"gmail": {"route": "<32 hex>", "topic": "projects/<project>/topics/<topic>",
           "service_account": "<push identity>@<project>.iam.gserviceaccount.com"},
 "slack": {"route": "<32 hex>"},
 "linear": {"route": "<32 hex>"},
 "github": {"route": "<32 hex>"}}
```

`/etc/atlas/server-url` gives the public address each callback is built from.

## Each app's notices

Set up for each user as they connect (`atlas/connections/instant_sources.py`), and again at every
start so a release reaches users connected before it; disconnecting stops each one at the app and
forgets its routes. A step that fails shows on Connectors as the app's needs-setup reason.
Each engine start also resumes source catch-up once: provider cursors for Google/Microsoft,
retained channel/thread pages for Slack, and a frozen updated-at issue window for Linear.
Paged work and temporary failures resume durably; successful passes never repeat on a timer.
Slack retention and Linear's removed/inaccessible issues limit retrospective reconstruction.
Deduplication uses fingerprints of actual Slack page messages and minimal authorized Linear
read-version markers, which survive temporary-context expiry and respect current task/source
scope. Durable startup generations distinguish repeated changes while keeping page retries stable.

- **Gmail.** The mailbox watches the shared door's topic (spam, the bin and promotions left out);
  each push carries the subscription's OIDC token, which the profile verifies against the door's
  address and service account. Once, in Google Cloud: a Pub/Sub topic in the OAuth client's
  project, `gmail-api-push@system.gserviceaccount.com` as its publisher, a push service account,
  and one authenticated push subscription to `https://<domain>/events/google/<gmail route>`.
- **Google Calendar and Drive.** Push channels for the calendars the user owns and their whole
  Drive, each to a route of the profile's own, renewed before they expire.
- **Outlook, OneDrive and Teams.** Graph subscriptions, made with the user's own sign-in, for their
  mail, calendar, OneDrive and Teams chats; Teams channels only where the company's admin
  consented to channel messages. Once: Microsoft publisher verification for the app, so companies
  let users consent themselves.

A calendar change wakes Atlas for what a person would see changed (time, title, people and their
replies, place, notes, link), never for the stamps Google or Graph rewrite with nothing changed
(etag, updated, changeKey), and a change to a repeating meeting wakes it once, not once per
occurrence (`atlas/api/google_calendar_versions.py`, `graph_calendar_versions.py`; live
2026-10-25 Google touching one daily series made 730 Wake-ups, twice).
- **Slack.** The app's one Events URL, `https://<domain>/events/slack/<slack route>` (verified
  by the gateway with `ATLAS_SLACK_SIGNING_SECRET` in root-owned `/etc/atlas/gateway-secrets.env`,
  and by each profile with `SLACK_SIGNING_SECRET` in the key file), reaches the user's DMs and the
  channels they're in; joining or leaving one sets their list up again. The app's user message
  event families and `member_joined_channel`, `member_left_channel`, `channel_left`,
  `group_left` and `im_created` are subscribed in its Event Subscriptions settings. The gateway
  answers Slack's signed URL check before anyone has connected, and sends an event to each user
  whose conversation it is or whom Slack's `authorizations` name (a first DM, a Slack Connect
  channel naming the customer's workspace).
- **Linear.** The OAuth app's webhook, `https://<domain>/events/linear/<linear route>`, serves
  every workspace that installs the app; its secret is `LINEAR_WEBHOOK_SECRET` in the key file.
  Every signed delivery is answered 200, as Linear requires.
  Each user's profile keeps only issues they are assigned to, created or follow.
- **GitHub.** The GitHub App's webhook, `https://<domain>/events/github/<github route>`, serves
  every account that installs the App; its secret is `GITHUB_APP_WEBHOOK_SECRET` in the key file.
  Once, in the App's settings (github.com/organizations/esoteria-hq/settings/apps/<app>): Webhook
  active, that URL, that secret, and under Permissions & events the events Check run, Check suite,
  Issue comment, Issues, Pull request, Pull request review, Pull request review comment, Pull
  request review thread and Push (the App's Checks read permission is what lets it subscribe to the check events). The gateway
  sends a delivery to each profile whose user's sign-in reaches its installation; each keeps only
  its user's picked Repositories. A CI failure, review or comment on the pull request of one of
  Atlas's coding jobs wakes the run that owns it, and any delivery starts the routines whose
  GitHub trigger it matches. GitHub never sends a delivery again by itself;
  one a profile couldn't take shows failed under the App's Advanced tab, to redeliver by hand.

A team-scoped Linear webhook for a routine still works as before: a workspace admin makes it,
`atlas linear-event` binds it in the profile and `profilectl linear-event <name> <route>
<connection-id> [--remove]` routes it (`docs/specs/2026-10-11-linear-and-figma.md`).

## Custom webhooks

A custom workflow's route is still routed by an admin: `profilectl source-event <name> custom
<route> [--remove]`. The gateway forwards exact POSTs only, at most 256 KiB, raw bytes and
headers untouched; a payload never selects its profile.

For custom callbacks, save the workflow disabled in Routines, configure its declared fields,
copy the returned route/secret to the sender, register the route and verify a signed test. The
profile enforces 8192 bytes, five-minute freshness, exact schema and per-generation delivery-ID
replay protection.
Rotation requires a new signed test before re-enabling; Stop/delete removes its binding.
Secrets are profile-private mode 0600 and never stored in gateway routing or model context.
See `docs/specs/2026-10-15-atlas-event-workflows.md` for the signature protocol and receipt ownership.

Local public API and gateway fixture tests verify routing and rejection behavior. They do not
prove production DNS, TLS, provider registration, renewal over a real lease, overnight recovery
or Linux systemd isolation. Complete those deployment checks explicitly before marking live
coverage verified.


## EC2 hibernation, independent backups and replacement

Hibernation is retired (`docs/adr/2026-10-29-fast-wake-is-a-firecracker-trial-not-ec2-hibernation.md`):
keep `hibernate` `false`; machines use ordinary stop and start on the Debian 13 image. What
follows describes the hibernation code, which stays in the tree.

The broker records each machine's image and hibernation capability. Changing `hibernate` in
`/etc/atlas/machines.json` affects new machines only. The initial accepted image is Ubuntu
22.04 x86-64; see `infra/cloud-computer/README.md`. Configure `hibernate: true`,
`root_disk_gb: 32`, `root_work_gb: 24` and optionally `root_kms_key_id` alongside the existing
settings. The adapter validates image/type support and RAM capacity before dispatch and requests
encrypted root and data volumes, disabled metadata and no role. AWS remains authoritative for
KMS/grant permissions; record an actual successful launch before rollout. Broker creation
intents use persisted EC2 client tokens; failed provisioning retains cleanup intent. Deleting
an unresolved creation looks up that token instead of allocating another instance.

`machine-data` is a root operator command installed with the server. It never runs in a Profile
or on a cloud computer. Configure root-owned `/etc/atlas/cloud-data.json`, mode 0600:

```json
{
  "daily_points": 7,
  "rollback_days": 7,
  "acceptance_report": "/etc/atlas/hibernation-acceptance.json"
}
```

Daily points are encrypted EBS data-volume snapshots independent of root/RAM state. They are
labelled **crash consistent**, so saved disk state is protected but an unsaved app buffer is not
a backup. `atlas-cloud-backups.timer` runs daily at 03:00 UTC with up to thirty minutes jitter;
failed owners fail the unit and retain the previous successful point. `machine-data status
<profile>` reports completion time and failures. Alert on a failed unit or a last successful
point older than 48 hours. After configuring permissions, enable the timer with the normal
server provisioning/update command. Manual operations:

```sh
machine-data backup <profile>
machine-data status <profile>
machine-data migrate <profile>
machine-data restore <profile> --snapshot <designated-encrypted-data-snapshot>
machine-data rollback <profile>
machine-data ordinary <profile>
machine-data retire <profile>
```

Migration/restore require a root-owned acceptance report with `accepted: true` and an `image_id`
matching the configured target. Populate it only from the designated synthetic AWS run below;
do not set it from unit tests, a container run or an estimate. The explicit launch opt-in is
also an operator gate: leave it off for production until that report exists.

The replacement journal is `/var/lib/atlas-machine-data/<profile>.json`, root-only, fsynced at
every phase. A broker maintenance hold survives restart, and both Profile units stop before
cutover. A normal migration recovers and drains the source, waits for ordinary EC2 stop, and
takes a consistent disk recovery point. Active terminal/native writers must finish or be
explicitly stopped; a busy source refuses migration. An explicit restore can use a designated
historical point when the source is unavailable; any remaining source is stopped first.

The replacement uses a persisted EC2 client token and snapshot lineage checks. Its private
release endpoint serves a one-time, root-authored restore plan from CURRENT Profile authority.
Before either execution UID starts, root maps original UIDs/GIDs to the new image, preserves
private modes, removes data for Tasks/Projects no longer present, retains deletion fences and
invalidates saved execution leases. Root refuses symlinked metadata. Saved sign-ins and
private control remain private. The guest stays held until the engine independently rechecks
current authority at wake; a historical disk never grants permission to run a deleted task.

After release/fence/isolation checks, the broker binding is replaced atomically. The Profile's
address/key and network allow rule are replaced while both units remain stopped; only then is
the broker hold released and the Profile restarted. Retrying the same command completes the
recorded phase. Keep the journal and source; do not manually start a retired source or release
a maintenance hold halfway through cutover. The old source remains stopped through the bounded
rollback window. `rollback` makes another replacement from CURRENT saved data with hibernation
disabled, so it never reattaches a stale pre-cutover disk after new writes. It is an ordinary
lifecycle fallback on the accepted image; release/image rollback requires a compatible pinned
release/image and the same held replacement procedure.

`retire` refuses without a recent successful backup of the current candidate and terminates
only recorded, stopped sources whose rollback window expired. Review the journal's `cleanup_pending` snapshot
IDs and AWS lineage before separately erasing expired migration recovery points or orphan
resources. Daily retention prunes completed daily points only after a new point completes;
failed/in-progress points require operator review. Profile retirement must explicitly erase
its current machine, recorded retired sources, candidate allocations, daily/migration snapshots
and KMS-retained copies according to the configured retention policy. No bulk Profile-tag
wipe command or public snapshot sharing permission is installed.

Backup dispatch creates a root-only attempt receipt before calling AWS. After an ambiguous
response, retry adopts the matching tagged snapshot; it refuses a second creation if AWS has
not exposed the first outcome. Check CloudTrail and snapshot operation tags before clearing an
unresolved attempt receipt. Never clear a receipt merely because one list request was empty.
Failed restore/cutover keeps the Profile held; repair the reported dependency and repeat the
same command. Changing its image, snapshot or identity halfway through needs an explicit
operator reconciliation rather than deleting the journal.

Use a designated backup operator/server role and exact deployment Region/account/Profile
conditions. `cloud-data-iam-policy.example.json` is an UNAPPLIED resource-specific inventory:
replace every placeholder with the designated volume/recovery-point ARN. The deployment owner
must configure CreateSnapshot/new-snapshot tagging and retention permissions with exact Profile
request/resource tags, and customer-KMS decrypt/data-key/grant permissions restricted to that
key and EC2 service. Do not attach a wildcard-Profile policy or the example unchanged. The
cloud computer and Profile receive none of these permissions. Beyond the describe calls launch
validation needs, the broker's IAM (`cloud-computers-iam-policy.json`) allows only its own
interval snapshots (see Cloud computers, Snapshots): creating them of cloud computers' disks and
deleting those tagged `atlas:backup-kind=interval`. Recovery snapshot launch permission belongs
to the designated operator. No IAM policy is attached by this implementation.

Before production opt-in record: account, Region, synthetic Profile, network, exact AMIs and
release, encrypted volumes/KMS identity, spending ceiling, and dated results for overnight forms
and native documents; private Take over; Stop/delete/access revocation while asleep; failed
hibernate/cold boot; required-release update and rollback; independent backup restore; interrupted
migration and current-data rollback; UID/firewall/metadata isolation. Record wake-to-ready times,
restore mode, active/idle/stopping intervals and actual AWS charges. The broker includes charged
hibernation transitions in uncertain estimates; configured monthly hours are an allowance, not
expected usage. Local checks do not establish a speed, cost or durability improvement.
