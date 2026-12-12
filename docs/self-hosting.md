# Running Atlas yourself

The details behind the README's Get Atlas: what the installer does, using Atlas on another
computer, running Atlas in Docker, running it from a checkout, and reading or copying its traces.

## The one-line installer

On a Mac, or on Linux on x64 or arm64:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash
```

It installs the engine as a service that starts when you log in, and the Atlas
app: in Applications on a Mac, and on Linux as `~/Applications/Atlas.AppImage`
with an entry in your apps menu. Open Atlas and it connects with no sign-in.
Running it again updates Atlas; `--uninstall` removes it.

Atlas compiles the Canvases it writes and runs its browser scripts with Node.js, so install
Node.js 24 on the computer Atlas runs on to have them; the installer adds the TypeScript they
compile with and the Playwright the scripts run with.

Where Linux has no systemd user session, such as a Docker container or WSL
without systemd, the installer starts Atlas itself. After a restart, start it
again with `atlas service start` (or `~/.local/share/atlas/atlas-service start`).
When you install over SSH on a headless Linux server with no display, the
installer skips the desktop app and enables systemd user lingering when
permitted so Atlas keeps running after you disconnect; if your server requires
root for that, run `sudo loginctl enable-linger "$USER"` once. In Docker,
Atlas's browser needs the container started with `--cap-add=SYS_ADMIN`. On arm64
Linux, Atlas's browser uses your own Google Chrome or Chromium, not a snap; the
installer says how to get one. To run Atlas in Docker, use its image instead
(below).

### Manage and check the service

Once installed, `atlas service` controls the background engine across macOS
(`launchctl`), Linux (`systemctl --user` or `atlas-service`), and Windows
(Scheduled Tasks):

```sh
atlas service status
atlas service restart
atlas service logs -n 100
```

Run `atlas doctor` to check the engine, Vault key, browser, Canvas compiler,
and disk space (`atlas doctor --json` for scripts).

### On Windows

On Windows 10 or 11 on an Intel or AMD PC, or Windows 11 on an ARM PC, paste
this in PowerShell, not run as administrator:

```powershell
irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1 | iex
```

It needs no administrator rights. The code goes to `%LOCALAPPDATA%\atlas` and
your profile to `~\.atlas`, and the engine and Atlas's Chrome run as two
Scheduled Tasks of your own, started when you sign in. It uses your Google
Chrome when it starts, else downloads Chrome for Testing, and downloads and
installs the Atlas desktop app for your PC's chip (`-NoApp` skips the app).
Running it again updates Atlas and keeps your data.

You can also download the Windows installer directly from
[GitHub Releases](https://github.com/esoteria-hq/atlas/releases), or run the app from a clone
(`bun run --cwd desktop dev`, `CONTRIBUTING.md`); it connects to this engine with no sign-in.

To pass flags, such as another port for the engine or removing Atlas:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1))) -Port 8710
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1))) -Uninstall
```

`-Uninstall` keeps your data in `~\.atlas`; add `-RemoveData` to delete it too.

## Use Atlas on another computer

Atlas can run on a computer you own, such as a Mac mini, a Linux box or a home
server, while you use the app on your laptop. Your chats, what Atlas knows and
your connections live on the computer Atlas runs on.

On that computer, install with `--listen` and the address your laptop reaches it
at, its address on your network or on Tailscale:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash -s -- --listen 192.168.1.20 --no-app
```

The engine then answers on every address of that computer, and the installer
prints a connect code. Running the installer again keeps `--listen`;
`--no-listen` serves this computer alone again. For the code later, or for
another address, run `atlas connect --address http://192.168.1.20:8700` there.

On a Windows PC, pass `-Listen` the same way, and `-NoListen` to undo it:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1))) -Listen 192.168.1.20
```

Windows Firewall keeps other computers out until an administrator lets them in.
When Windows asks whether Python may use your networks, press **Allow**, or run
the command the installer ends with in PowerShell as administrator. That command
lets in Atlas's engine alone, on networks Windows counts as private or work ones
(Tailscale's counts as private). An update can move Atlas to a new Python, which
Windows asks about again: run the command that update printed. `-NoListen` and
`-Uninstall` print the command that takes it back.

The code holds the address and the key to your Atlas. Paste it only in your own
Atlas app, and share it with no one. Over plain http, the key and everything
Atlas shows cross the network unencrypted: use it only on your own private
network or a VPN such as Tailscale, and across the internet put HTTPS in front
of the engine with a reverse proxy and give `atlas connect` that `https://`
address.

In the Atlas app on your laptop, open **Settings → Where Atlas runs**, paste the
code under **Connect to another computer**, and press **Connect**. On a new
laptop, Welcome's **Atlas already runs on another computer? Connect to it** does
the same without setting Atlas up there. The app checks that the code reaches a
working Atlas before it changes anything, then opens again on that Atlas. A
wrong code, or one whose computer it can't reach, says why and changes nothing.

**Use this Mac** (or **Use this PC** / **Use this computer** on Windows and
Linux) in the same place switches back to the Atlas on your laptop, or sets one
up there if there is none. Switching never moves or deletes anything on either
computer. While the app uses another computer, the laptop's own connection waits
in `~/.atlas/client-here.json`.

### Use Atlas in a browser and behind a reverse proxy

The Docker image, bare-metal installs (`install.sh` and `install.ps1`), and any
checkout with `bun run --cwd desktop web:build` built also serve the Atlas web
app from the engine itself. Bare-metal installers download the signed web and
Canvas runtime bundle automatically when published, copy pre-built assets from a
local `--from` checkout, or build them locally when passed `--web` (`-Web` on
Windows); pass `--no-web` (`-NoWeb`) to skip it. Open `http://<host>:8700/` (or
your `https://` address) in a browser: `/` redirects to `/app`, and signing in
at `/sign-in` accepts either a connect code from `atlas connect` or the engine
token.

If you put a reverse proxy (Caddy, nginx, Traefik, Tailscale Serve, or
Cloudflare Tunnel) in front of the engine:

- Forward WebSocket upgrades (`Upgrade` and `Connection`) so `/ws`, `/screen`,
  and `/voice/*` stay connected.
- Forward `Host` and `X-Forwarded-Proto: https`, or set
  `ATLAS_PUBLIC_URL=https://atlas.example.com` in the engine environment, so
  OAuth sign-in returns and secure session cookies match your public URL.
- Use `https://` (or `localhost` / Tailscale Serve) if you use voice,
  microphone, or clipboard features in a browser: browsers restrict those APIs
  on plain remote `http://` origins.

### Back up or move Atlas to another computer

To back up your profile or move Atlas between a laptop, Mac mini, Linux server,
Windows PC, or Docker container:

```sh
atlas export ~/atlas-backup.tar.gz
```

`atlas export` takes a consistent online SQLite backup (safe while the engine is
running), packs your chats, memories, Rolodex, configuration, and sealed
credentials into a `0600` archive, skips transient locks and re-downloadable
speech models, and copies `ATLAS_VAULT_KEY` from your OS keychain into the
archive's `keys.env` so it opens on another operating system. Keep the archive
private, or pass `--no-vault-key` to store the Vault key separately.

On the new computer, restore the archive and restart the service:

```sh
atlas import ~/atlas-backup.tar.gz
atlas service restart
```

`atlas import` checks the archive and SQLite integrity before writing, seals
permissions (`0700` on the profile and `credentials/`, `0600` on secrets), and
refuses to overwrite an existing profile unless `--force` is passed.

What stays on the computer Atlas runs on: your Claude or ChatGPT plan needs
Claude Code or Codex there, and Google, Microsoft and Slack connect through an
app you register with each, as on any Self-hosted Atlas that isn't the Mac
app's own (**Connectors** shows you how).

### Behind a company proxy that inspects HTTPS

The Atlas app ignores `NODE_EXTRA_CA_CERTS`. A release turns off the setting
that reads it, along with `NODE_OPTIONS`, so no other program can change how the
app runs. A certificate your company's proxy signs with can't be added that way
for the requests the app makes itself, such as those to your engine at an
`https://` address.

Instead, add the company's certificate to the computer's own trust store
(Keychain Access on a Mac, the Windows certificate store, the system's
certificate store on Linux), and start the app with `NODE_USE_SYSTEM_CA=1` set.
The app's own requests then trust what the computer trusts. Its window already
does, without the setting.

- **Mac:** run `launchctl setenv NODE_USE_SYSTEM_CA 1`, then quit and open
  Atlas. It lasts until you restart the Mac.
- **Windows:** run `setx NODE_USE_SYSTEM_CA 1` in PowerShell, then quit and open
  Atlas.
- **Linux:** start it as `NODE_USE_SYSTEM_CA=1 ~/Applications/Atlas.AppImage`.

## Sign out

**Settings → Account → Sign out of Atlas** ends the app's key with your Atlas.
Every window using that key stops at once: this one, and any on another computer
you connected with a code. While the app uses Atlas on another computer, it also
deletes its copy of the key to the Atlas set up on this Mac, which stays signed
in for every computer that uses it. To use that Atlas from this Mac again, run
`atlas setup` on this Mac; it makes a new key, so computers you had connected to
it need a new code from `atlas connect`.

First, a meeting still recording stops, and it and any recording waiting to be
sent go to your Atlas, for up to two minutes. Then the app deletes what it kept
for you on this computer: drafts, Glances not yet sent, any recording that
couldn't be sent, saved copies of pages, and its log and crash reports. If one
of them can't be deleted, the signed-out screen says which, with **Try deleting again**.
Your chats, what Atlas knows and your connections stay in your Atlas,
and Gmail and your other connections stay connected; remove one in
**Connectors** to disconnect it.

To come back on the Mac where Atlas runs, press **Sign in on this Mac** on the
signed-out screen. It makes a new key on this Mac, as setting Atlas up did, so
you need no Terminal. Computers you had connected need a new code from
`atlas connect`. If your Atlas still has a key another computer uses, the app
won't replace it and asks you to run `atlas setup` instead. For Atlas on another
computer, run `atlas connect` there and paste the code on the signed-out screen.

If the key was ended somewhere else (another computer signed out, or someone ran
`atlas setup`), this computer only forgets the drafts typed here. It keeps its
log, so a debug report can still show what happened.

## Run in Docker

Atlas's image runs anywhere Docker does, on x64 or arm64: a home server, a NAS,
a cloud server or your own computer. The engine and Atlas's browser run in one
container, and everything of yours stays in a Docker volume, never in the image.

```sh
docker run -d --name atlas --restart unless-stopped --cap-add=SYS_ADMIN --stop-timeout 120 \
  -p 127.0.0.1:8700:8700 -v atlas-data:/data ghcr.io/esoteria-hq/atlas
```

Or use the repository's `docker-compose.yml`: `docker compose up -d`.

`--cap-add=SYS_ADMIN` lets Chrome's sandbox start in the container; Atlas never
browses without it. Nothing in the container runs as root, so no Atlas process
holds that capability. Without it Atlas still runs but can't browse, and the
app says how to start the container again.

Then connect the Atlas app. On the computer running Docker:

```sh
docker exec atlas atlas connect
```

It prints a connect code. Paste it in the app's **Settings → Where Atlas
runs**, or on Welcome under **Atlas already runs on another computer?**
([Use Atlas on another computer](#use-atlas-on-another-computer)).

- **The app on the same computer:** run it as above. The engine is reachable
  from this computer only.
- **The app on another computer:** publish the port on an address that
  computer can reach, such as `-p 192.168.1.20:8700:8700`, and run
  `docker exec atlas atlas connect --address http://192.168.1.20:8700`. Over
  plain http the key and everything Atlas shows cross the network
  unencrypted, so use it only on your own private network or a VPN such as
  Tailscale. Across the internet, put HTTPS in front of the engine with a
  reverse proxy and give that `https://` address.
- Start the container with `--hostname` (such as `--hostname home-server`) for
  the name Settings shows; Docker's own is the container's id.

To update, pull the new image and start a new container on the same volume;
your data, Vault key and token stay:

```sh
docker pull ghcr.io/esoteria-hq/atlas
docker rm -f atlas
# then the docker run command above
```

The volume `atlas-data` holds your profile (`/data/atlas`) with its `keys.env`,
the key to your Vault and your saved sign-ins: back it up securely. Once it
holds a saved sign-in or a Vault item, a volume restored without the
`ATLAS_VAULT_KEY` line in its `keys.env`, or with another profile's key there,
won't start: the container stops as it starts, and with `--restart
unless-stopped` Docker starts it again and again, waiting longer each time. Each
start says why in `docker logs atlas`, and none makes a new key, which couldn't
open what the old one sealed. The Atlas app doesn't show this reason for Atlas in
Docker, only that it can't reach Atlas: look in `docker logs atlas`. Put the
right line back from a container of its own on the same volume (the last
`ATLAS_VAULT_KEY` line in `keys.env` is the one Atlas uses), then start Atlas:

```sh
docker run --rm -v atlas-data:/data --entrypoint sh ghcr.io/esoteria-hq/atlas \
  -c 'umask 077 && echo "ATLAS_VAULT_KEY=<your key>" >> /data/atlas/keys.env'
docker restart atlas
```

To keep it in a folder of your own instead, give the folder to the container's user, uid 1000
(`sudo chown -R 1000:1000 <folder>`), and mount it with `-v <folder>:/data`.
Choose your AI in **Settings → Language**: your own AI key works as it is. The
chat's side pane shows Atlas's browser from a container too, and you take it
over there. Only Open in a window, which opens it in a window of its own,
needs a screen, and a container has none.

Each new message in a chat carries on in the same Atlas's Chrome, on the page
the last one left: fill in a form on the Screen, hand it back, and ask Atlas to
submit it. With the Screen closed, Atlas's Chrome closes about a minute after
Atlas finishes; the next message reopens the page with what you typed, except a
password or a file you chose.

On Linux and on a Windows PC, Atlas reads the documents in your Desktop,
Documents and Downloads folders for its Rolodex and for chat; on Windows, where
Windows keeps them, OneDrive's included. In Docker, mount your documents at
`/documents` by adding `-v "$HOME/Documents:/documents:ro"` to the `docker run`
command. Mount nothing inside `/data`: Docker would make a folder there that
Atlas can't write, and Atlas stops. To leave a folder out, add it to
`~/.atlas/config.yaml` (in Docker, `/data/atlas/config.yaml`) under `files:`, as
in `downloads: off`. Use `files: false` to leave out all of them. Atlas never
opens where keys and sign-ins are kept,
such as `~/.ssh`, browser profiles, password managers, `~/.atlas` itself and
files named like keys; on Windows, nothing under `AppData`.

## Run from this checkout

Start in the root of your Git checkout. This installs the engine and its local
browser service from your checked-out commit. The installer starts the engine at
login with a launch agent on a Mac and a systemd user service on Linux, or
starts it itself where Linux has no systemd user session.

```sh
bash scripts/install.sh --from "$PWD" --ref "$(git rev-parse HEAD)" --no-app
```

To run the matching desktop app from the same checkout, install Node.js 24 and
run the following commands. The first command installs the version of Bun pinned
by the project.

```sh
node scripts/install-bun.mjs
export PATH="$HOME/.bun/bin:$PATH"
python3 scripts/desktop_packages.py
bun run --cwd desktop dev
```

Only esoteria can build the signed Mac download, which connects Google and Microsoft in one
click. A build from source connects them through an app you register with each, and
**Connectors** shows you how.

Open **Settings → Language** to configure your AI provider. The provider receives
the requests it answers. Atlas stores its chats and run traces in the local
profile, under `~/.atlas` by default. To copy traces to Langfuse, see
[Copy traces to your own Langfuse](#copy-traces-to-your-own-langfuse). Back up
the profile securely, and keep a copy of the key to your Vault, which also opens
your saved sign-ins. On a Mac the key is in your login Keychain, under
`ai.esoteria.atlas`; `security find-generic-password -s ai.esoteria.atlas -a
ATLAS_VAULT_KEY -w` shows it (a profile outside `~/.atlas` has its own item, which
the installer names when it makes it). Elsewhere it's in the profile's `keys.env`
file. To restore a profile on another computer or in another folder, add the
line `ATLAS_VAULT_KEY=<your key>` to its `keys.env` before you run the installer:
it won't make a new key for sign-ins or Vault items sealed with an old one.

Once your profile holds a saved sign-in or a Vault item, Atlas won't start
without that key, nor with another profile's. Its engine stops at once and says which profile and which
`keys.env` need the key back; the app shows the same words under "Atlas didn't
start", and so do the engine's log and `journalctl --user -u atlas`. Put the
line back and start Atlas again: run the installer again, or `systemctl --user
restart atlas` where systemd runs it on Linux. On a Mac or a Windows PC,
Atlas starts again by itself within 10 seconds once the key is in `keys.env`
(or, on a Mac, once the login Keychain can be read).

Meeting recordings are transcribed on your Atlas engine by default. The first
recording downloads about 800 MiB of local models. Transcription runs offline
after that and needs no API key. A Write-up uses the model you choose in Settings.

## Read your traces

Atlas keeps a trace of each run: what started it, every model call as sent, each tool call and
its result, and how the run ended. The traces live in your profile, `~/.atlas` by default, and
never leave your computer unless you copy them to your own Langfuse. Deleting a chat deletes its
traces.

The installer puts the `atlas` command on your PATH. Open a new terminal after installing to use
it. The list prints times in UTC; add an offset such as `-08:00` to give a time in your own zone.
Each run's line shows its run id and its chat's session id.

```sh
atlas trace list                    # the newest 50 runs
atlas trace list --since 2026-12-03T04:00-08:00 --until 2026-12-03T05:00-08:00
atlas trace list --since 24h --grep "Acme renewal"
atlas trace list --session <the first 8 characters of a session id>
atlas trace list --failed           # runs that failed, crashed or got a thumbs-down
atlas trace show <run id>           # one run, every model call as sent
atlas trace timeline --since 24h    # runs and cards in time order
```

## Copy traces to your own Langfuse

Atlas keeps a trace of every run in your profile. It can also copy each trace to
a [Langfuse](https://langfuse.com) project of your own, on Langfuse Cloud or a
server you run. Copying is off until you set it up.

A trace holds each model call and tool call of a run in full, including the
mail, documents and other content from your apps that the run read. Atlas
removes secrets and records pictures only as their size. While copying is on,
it deletes its copies after 90 days, and when you delete the chat they came
from. Traces recorded before you set it up are copied too.

Create a Langfuse project and its API keys, then run the following command. It
asks for the public key (`pk-lf-...`) and the secret key (`sk-lf-...`).

```sh
atlas langfuse set https://cloud.langfuse.com
```

For Langfuse's US region, use `https://us.cloud.langfuse.com`. For your own
server, use its address. Atlas saves the address in `~/.atlas/config.yaml` and
the keys in `~/.atlas/keys.env`. The engine starts copying within a few seconds,
without a restart.

`atlas langfuse check` sends a test run to the project, reads it back and
deletes it. It leaves an empty dataset named `conformance`.

`atlas langfuse off` stops copying and removes the address and keys. Copies
already in Langfuse stay there until you delete them, and so do the copies in a
Langfuse you used before you set another address.

