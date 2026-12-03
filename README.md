# Atlas

Atlas is a proactive agent that runs on your Mac. Ask it for something in chat,
and it also picks up work nobody asked for: it reads your mail, calendar and apps,
drafts what needs your yes, and brings you what needs you. It is free and runs on
your own Claude or ChatGPT plan, or an AI key you choose.

The desktop app talks to a Python engine on your computer. When Atlas browses, it
uses a separate Chrome profile. **Take over** opens its window and **Hand back**
returns control to Atlas.

## Run from this checkout on a Mac

Start in the root of your Git checkout. This installs the engine and its local
browser service from your checked-out commit. The installer uses a launch agent
to start the engine at login.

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
