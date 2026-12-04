# Atlas

Atlas is a proactive agent that runs on your Mac or Linux computer. Ask it for something in chat,
and it also picks up work nobody asked for: it reads your mail, calendar and apps,
drafts what needs your yes, and brings you what needs you. It is free and runs on
your own Claude or ChatGPT plan, or an AI key you choose.

The desktop app talks to a Python engine on your computer. When Atlas browses, it
uses a separate Chrome profile. **Take over** opens its window and **Hand back**
returns control to Atlas.

## Install

On a Mac, or on Linux on x64 or arm64:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash
```

It installs the engine as a service that starts when you log in, and the Atlas
app: in Applications on a Mac, and on Linux as `~/Applications/Atlas.AppImage`
with an entry in your apps menu. Open Atlas and it connects with no sign-in.
Running it again updates Atlas; `--uninstall` removes it.

Where Linux has no systemd user session, such as a Docker container or WSL
without systemd, the installer starts Atlas itself. After a restart, start it
again with `~/.local/share/atlas/atlas-service start`. In Docker, Atlas's browser
needs the container started with `--cap-add=SYS_ADMIN`. On arm64 Linux, Atlas's
browser uses your own Google Chrome or Chromium, not a snap; the installer says
how to get one. To run Atlas in Docker, use its image instead (below).

## Run in Docker

Atlas's image runs anywhere Docker does, on x64 or arm64: a home server, a NAS,
a cloud server or your own computer. The engine and Atlas's browser run in one
container, and everything of yours stays in a Docker volume, never in the image.

```sh
docker run -d --name atlas --restart unless-stopped --cap-add=SYS_ADMIN --stop-timeout 120 \
  -p 127.0.0.1:8700:8700 -v atlas-data:/data ghcr.io/esoteria-hq/atlas
```

`--cap-add=SYS_ADMIN` lets Chrome's sandbox start in the container; Atlas never
browses without it. Nothing in the container runs as root, so no Atlas process
holds that capability. Without it Atlas still runs but can't browse, and the
app says how to start the container again.

Then connect the Atlas app. On the computer running Docker:

```sh
docker exec atlas atlas-connect
```

It prints one line. Paste it in a terminal on the computer where you use the
Atlas app, then open Atlas. The line writes `~/.atlas/client.json` there with
the engine's address and token, in place of any Atlas the app used before.

- **The app on the same computer:** run it as above. The engine is reachable
  from this computer only.
- **The app on another computer:** publish the port on an address that
  computer can reach, such as `-p 192.168.1.20:8700:8700`, and run
  `docker exec atlas atlas-connect --address http://192.168.1.20:8700`. Over
  plain http the token and everything Atlas shows cross the network
  unencrypted, so use it only on your own private network or a VPN such as
  Tailscale. Across the internet, put HTTPS in front of the engine with a
  reverse proxy and give that `https://` address.

To update, pull the new image and start a new container on the same volume;
your data, Vault key and token stay:

```sh
docker pull ghcr.io/esoteria-hq/atlas
docker rm -f atlas
# then the docker run command above
```

The volume `atlas-data` holds your profile (`/data/atlas`) with its `keys.env`,
the key to your Vault: back it up securely. To keep it in a folder of your own
instead, give the folder to the container's user, uid 1000
(`sudo chown -R 1000:1000 <folder>`), and mount it with `-v <folder>:/data`.
Choose your AI in **Settings → Model**: your own AI key works as it is. Take
over can't show Atlas's browser from a container, which has no screen.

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

Only Esoteria can build the signed Mac download, which connects Google and Microsoft in one
click. A build from source connects them through an app you register with each, and
**Connectors** shows you how.

Open **Settings → Model** to configure your AI provider. The provider receives
the requests it answers. Atlas stores its chats and run traces in the local
profile, under `~/.atlas` by default. To copy traces to Langfuse, see
[Copy traces to your own Langfuse](#copy-traces-to-your-own-langfuse). Back up
the profile securely, including its `keys.env` file, which holds the key to your
Vault.

Meeting recordings are transcribed on your Atlas engine by default. The first
recording downloads about 800 MiB of local models. Transcription runs offline
after that and needs no API key. A Write-up uses the model you choose in Settings.

## Read your traces

Atlas keeps a trace of each run: what started it, every model call as sent, each tool call and
its result, and how the run ended. The traces live in your profile, `~/.atlas` by default, and
never leave your Mac unless you copy them to your own Langfuse. Deleting a chat deletes its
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

## Report a bug

Choose **Help → Save a debug report…** (on Linux, in the tray's menu) and attach the
file it saves to a [bug report](https://github.com/esoteria-hq/atlas/issues/new?template=bug_report.yml).
It holds Atlas's logs and, if you include it, the open chat's messages and what Atlas
read for it. GitHub issues are public, so read the report first and remove anything
private.

## Develop and test

Work in this repository for changes to the engine, desktop, and bundled skills.
With Git, uv, Node.js 24 and the desktop dependencies above, you can install the
Python dependencies, run a focused engine test, and build the desktop app.

```sh
uv sync --locked
scripts/test.sh tests/test_config.py
bun run --cwd desktop build
```

Before opening a pull request, run `scripts/check changed` on your branch.
For a change to the running app, include the steps you drove and the result.
See the [contributor instructions](AGENTS.md) and [coding standards](CODING_STANDARDS.md).

## License

Esoteria licenses its own Atlas code and documentation under the [MIT License](LICENSE).
Third-party material retains its own terms. See [third-party notices](THIRD_PARTY_NOTICES.md)
and the notices accompanying individual files. See [NOTICE](NOTICE) for Atlas trademarks.
