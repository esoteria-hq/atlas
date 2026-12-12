# Contributing to Atlas

Thanks for helping. Everyone who takes part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Ways to help

- **Report a bug.** In Atlas, choose **Help → Save a debug report…** (on Linux and Windows, in the
  tray's menu) and attach the file to a [bug report](https://github.com/esoteria-hq/atlas/issues/new?template=bug_report.yml).
  Issues are public: read the report first and remove anything private.
- **Suggest a feature.** Open a [feature request](https://github.com/esoteria-hq/atlas/issues/new?template=feature_request.yml)
  and say what you were trying to get done.
- **Report a security problem** privately, never in an issue: [SECURITY.md](SECURITY.md).
- **Send a pull request**: a fix, a connector, a skill, or better docs.

## Sending a pull request

1. **Say what you'll change first** when it's more than a small fix: open an issue, or comment
   on one, so we can agree on the approach before you put in the time.
2. **Fork the repository and make a branch** from `main`.
3. **Build and test** with the steps below. Write the test first: a failing test that shows the
   bug or the missing behaviour, then the change that makes it pass.
4. **Read the guide for the part you change.** Each part (`atlas/`, `atlas/tools/`, `desktop/`,
   `atlas/api/`) has an `AGENTS.md` naming the files that hold its detail. Use the words the
   code already uses; `scripts/glossary_words.json` lists phrases to avoid and the term to say.
5. **Run `scripts/check changed`** before you push. It runs what your change can break and the
   checks that hold the standards every change keeps.
6. **Open the pull request** and fill in its template: what changed and why, what you tried in
   the running app (or why nothing could be), and before and after pictures for a screen
   change.
7. **Keep it to one change.** A small pull request gets reviewed sooner. CI has to pass before
   it merges.

A maintainer reviews it, may ask for changes, and merges it once it's ready. What you send comes
in under Atlas's license (see the end of this page).

Working with an AI coding agent? `AGENTS.md` (and `CLAUDE.md`, which points to it) is written
for it: point the agent there first.

## Build, test and run your own

The rest of this page takes you from a fresh clone to a passing `scripts/check` and an Atlas of
your own, running on your computer with your own keys. You need no Esoteria account, server or
key for any of it.

## What you need

- macOS, Linux on x86-64 or ARM64, or Windows 10 or 11. The engine and the desktop app run on all
  three, but `scripts/check` is bash, so the checks run on a Mac or Linux; on Windows, run pytest
  directly on the engine tests that hold there (the list in `.github/workflows/windows-engine.yml`).
- git, [uv](https://docs.astral.sh/uv/) (it installs the Python 3.12 the engine pins) and
  Node 24. The repo pins its own Bun and hk; the steps below install them.
- For the engine's tests: LibreOffice (Writer, Calc, Impress), poppler, ffmpeg and the DejaVu and
  Liberation fonts, which the file reading and file making tests run for real. On Ubuntu:
  `sudo apt-get install libreoffice-writer libreoffice-calc libreoffice-impress poppler-utils fonts-dejavu fonts-liberation ffmpeg`.
- For the cloud computer's tests: Google Chrome or Chromium on `PATH` (`google-chrome-stable`,
  `google-chrome`, `chromium` or `chromium-browser`).
- Docker, only to drive the real app in a Linux container (`infra/verify-linux/`) or to run
  Atlas's cloud computer on your computer.

## Build

```sh
git clone <this repository> atlas && cd atlas
uv sync                                        # the engine and its dev tools
node scripts/install-bun.mjs                   # the pinned Bun, into ~/.bun/bin
export PATH="$HOME/.bun/bin:$PATH"
bun install --cwd desktop                      # the desktop app's packages
node scripts/install-hk.mjs                    # the pinned hk, which runs the git hooks
git config core.hooksPath .githooks            # a commit formats and lints; a push runs scripts/check changed
python3 scripts/formal.py install              # pinned Java, TLC and Lean for the formal models, in ~/.cache/atlas-formal
```

## Test

```sh
scripts/check                                  # everything CI runs; it takes a while
scripts/check python-static                    # one part: python-static, python-tests, cloud-computer,
                                               # desktop (desktop-static, desktop-builds, desktop-tests), formal
scripts/check changed                          # what your branch's changes can break, as the push hook runs it
scripts/test.sh tests/test_config.py           # some of the engine's tests
bun run --cwd desktop test tests/renderer/needs.test.ts   # one of the desktop's test files
```

No test reads a real key or reaches a real provider. Each engine test runs against a throwaway
`ATLAS_HOME`, and every model, search and app it calls is a fake in `tests/fakes/`. Tests known to
fail on a loaded machine are listed in `docs/flaky-tests.md`.

[Tear](https://github.com/anomalyco/tear) generates sequences of out-of-order chat events,
lost requests and reconnects against the desktop code in `desktop/src/shared/`. Each nightly
run uses its workflow run number as the seed and tries 500 sequences per test. The tests use
an in-memory store and a simulated socket. Bombadil explores the built app separately.

```sh
bun run --cwd desktop test:tear
bun run --cwd desktop test:tear --runs 500 --seed 42
```

On failure, download `tear-evidence` from the `tear` workflow. In `output.log`, find the
`replay:` line and run its command from `desktop/` with `bun run` before `tear test`.
Add `--twice` to check that both replays agree. The JSON report also holds the failing
steps and replay token.

To drive the real app the way a user would (the engine and the built desktop app, in a Linux
container, with a scripted model):

```sh
infra/verify-linux/verify up --fixture productivity
infra/verify-linux/verify screenshot needs-you/open
infra/verify-linux/verify down                 # every run ends with down
```

The driver's commands and each feature's cases are in `.claude/skills/verify-atlas/`.

## Run your own Atlas

A Self-hosted Atlas is the engine on your own Mac, Linux computer or Windows PC, with its profile
in `~/.atlas`, and the desktop app connected to it with no sign-in.

**With the installer**, from your clone (or any git address) and branch:

```sh
bash scripts/install.sh --from "$PWD" --ref main
```

It installs Atlas's code with its own uv and Python into `~/.local/share/atlas`, makes your profile
in `~/.atlas` with its own Vault key in `~/.atlas/keys.env`, or on a Mac in your login Keychain
(keep a copy: what the Vault and your saved sign-ins hold opens only with it), and runs the engine on `127.0.0.1:8700`, started at login and again if it
stops (a launchd agent on a Mac, a systemd user service on Linux). Running it again updates Atlas
from the same `--from` and `--ref` and keeps your data; `--uninstall` removes it. Every flag and
self-hosting option: [docs/self-hosting.md](docs/self-hosting.md).

On a Windows PC, `scripts/install.ps1` does the same in Windows PowerShell, with the same flags,
with no administrator rights: the code goes to `%LOCALAPPDATA%\atlas`, and the engine and Atlas's
Chrome run as two Scheduled Tasks of your own, started at sign-in.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -From $PWD
```

**By hand**, from the clone:

```sh
uv run atlas migrate                           # make or update the profile's database (in ~/.atlas, or $ATLAS_HOME)
uv run atlas setup                             # a token, and the desktop app on this computer connected to this engine
set -a; . ~/.atlas/keys.env; set +a            # your keys: the engine reads them from its environment
uv run atlas serve                             # the engine and its background jobs, on 127.0.0.1:8700
```

To use the engine from another computer, run `atlas setup --address <an address that computer
reaches>` and connect the app there.

### Your keys

The engine reads every key from its environment; the installed service loads them from the
profile's `keys.env` (one `NAME=value` a line, readable only by you). Put yours there:

- **The model.** Either your own plan, chosen in the app's Settings › Language (Claude: run
  `uv sync --extra claude`, install Claude Code and sign in once with `claude`; ChatGPT: install
  Codex with `npm install -g @openai/codex` and run `codex login`), or an API key for the model
  `config/models.yaml` names: `DEEPSEEK_API_KEY` for the default, `OPENAI_API_KEY` or
  `MOONSHOT_API_KEY` for the others.
- **The web.** With no key, Atlas searches and reads the web in its own Chrome, which the
  installer sets up (`atlas chrome set-up --port 8791` by hand). `TAVILY_API_KEY` and
  `PERPLEXITY_API_KEY` add search through those services.
- **Speech.** Dictate, Compose, meetings and the recordings and videos sent in chat are heard on
  your computer by default, with a model the engine downloads once in the background.
  `DEEPGRAM_API_KEY` enables Deepgram for a voice memo's speech, and for all listening if you put
  `speech_model: deepgram-nova-3` under `voice:` in the profile's `config.yaml` and restart the engine.
- **Apps.** An app that signs in with OAuth (Google, Microsoft, Slack, Notion and the rest) needs an
  OAuth app registered with that provider for your Atlas; until it has one, the Connectors page
  doesn't offer it. Each connector's keys and setup: `docs/guides/engine/connectors.md` and the
  specs it points to.

Which settings and keys the engine reads, in full: `docs/guides/engine/config.md`.

### The cloud computer

Atlas works on a computer of its own (a browser, a terminal, files, the Screen). On your machine it
runs in Docker: `uv run atlas cloud-computer docker`, then restart `atlas serve`
(`docs/adr/2026-11-28-a-self-hosted-atlas-runs-its-cloud-computer-in-docker.md`). Without it,
Atlas browses in its own Chrome on your computer
(`docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`).

### The desktop app and its updates

- **Prebuilt releases.** On Mac and Linux the installer downloads the app (`--no-app` leaves it
  out), and [GitHub Releases](https://github.com/esoteria-hq/atlas/releases) carries installers for
  Mac, Linux and Windows. The app connects to your engine with no sign-in and updates itself from
  its release feed. That feed carries only the app: your engine updates when you run the installer
  again, or pull and restart it.
- **Your own build.** `bun run --cwd desktop dev` runs the app from your clone, with hot reload.
  A build of your own has no updater and says so: to update it, pull, run
  `bun install --cwd desktop` and run or build it again. To ship builds that update themselves from
  a feed of your own, `bun run --cwd desktop package` builds one on Mac, Linux or Windows with your
  signing settings and `ATLAS_DESKTOP_UPDATE_URL` set to the HTTPS address you publish the builds at
  (`scripts/package-desktop.mjs` names every setting it needs;
  `docs/specs/2026-10-10-desktop-updates-and-releases.md`).

### What this repository leaves out

Esoteria's hosted service, which runs many users' profiles on its own servers (accounts and
billing, its public website, the broker that starts cloud computers in its cloud, its deploys and
monitoring), isn't part of this repository. Everything a Self-hosted Atlas runs is.

## Your contributions' license

Atlas is under the Apache License, Version 2.0 (`LICENSE`). Whatever you send in a pull request
comes in under the same license, as its section 5 says; there is nothing else to sign. Code you
didn't write keeps its own license: credit it in `THIRD_PARTY_NOTICES.md` and keep its notice
with the files.
