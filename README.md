# Atlas

Atlas is a proactive agent that runs on your Mac. Ask it for something in chat,
and it also picks up work nobody asked for: it reads your mail, calendar and apps,
drafts what needs your yes, and brings you what needs you. It is free and runs on
your own Claude or ChatGPT plan, or an AI key you choose.

The desktop app talks to a Python engine on your computer. When Atlas browses, it
uses a separate Chrome profile. **Take over** opens its window and **Hand back**
returns control to Atlas.

## Run from this checkout

On a Mac, start in the root of your Git checkout. This installs the engine and
its local browser service from your checked-out commit. The installer uses a
launch agent to start the engine at login.

```sh
bash scripts/install.sh --from "$PWD" --ref "$(git rev-parse HEAD)" --no-app
```

On a Windows PC, the engine installs from the checkout in PowerShell. Two
Scheduled Tasks start it and Atlas's Chrome when you sign in.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -From $PWD -NoApp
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
