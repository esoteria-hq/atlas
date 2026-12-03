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
how to get one.

On Linux and on a Windows PC, Atlas reads the documents in your Desktop,
Documents and Downloads folders for its Rolodex and for chat; on Windows, where
Windows keeps them, OneDrive's included. In Docker, mount your documents into the
profile at `~/.atlas/documents`, for example with
`-v "$HOME/Documents:/root/.atlas/documents:ro"`. To leave a folder out, add it to
`~/.atlas/config.yaml` under `files:`, as in `downloads: off`. Use `files: false`
to leave out all of them. Atlas never opens where keys and sign-ins are kept,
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

Open **Settings → Model** to configure your AI provider. The provider receives
the requests it answers. Atlas stores its chats and run traces in the local
profile, under `~/.atlas` by default. Trace export to Langfuse requires a
configured endpoint and project credentials. Back up the profile securely,
including its `keys.env` file, which holds the key to your Vault.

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
