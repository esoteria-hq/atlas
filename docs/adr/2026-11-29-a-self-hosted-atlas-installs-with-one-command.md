# A self-hosted Atlas installs with one command

Status: accepted (2026-11-29, ESO-612).

A Self-hosted Atlas took several commands to set up: clone the code, `uv sync`, `atlas setup`,
start `atlas serve`, and keep it running. A user who isn't a developer won't do that. Hermes Agent
installs with one pasted line, and so does Claude Code. Atlas now does too:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash
```

This is step 1 of 3. Step 2 has the Mac app run the same script on its first launch, and step 3
is a download page that serves it.

## Decision

- **One script, `scripts/install.sh`, for install, update and uninstall.** Running it again
  updates the code and the packages and restarts the engine. `--uninstall` removes the service
  and the code; `--remove-data` also deletes the profile. It lives in `scripts/` so the test
  selection reaches it and the website can serve it from a fixed path later.
- **Written for macOS's `/bin/bash` 3.2 and for BSD and GNU tools alike**, since `curl | bash`
  runs whatever `bash` the computer has. The script only defines functions until its last line,
  so a download cut short runs nothing.
- **It never asks.** Flags replace questions, every exit code means one thing (listed at the top
  of the script), and `--machine` prints tab-separated progress lines. The Mac app will run it
  this way, with no terminal.
- **Atlas's own uv, pinned and checked.** uv 0.11.2, as the server pins it, downloaded from its
  GitHub release and checked against a SHA-256 in the script. It lives with its Python and cache
  in Atlas's own folder, so the user's own uv, Python and settings are never used or changed.
- **The code is a git checkout** in `~/.local/share/atlas/code`, fetched at one commit. `--from`
  takes another address or a local folder (the public repository is still private), `--ref` a
  branch, tag or commit; both are remembered for the next run. The profile stays where the engine
  and the app already look for it, `~/.atlas` (or `ATLAS_HOME`), apart from the code, so removing
  the code never touches the user's data.
- **A profile that exists is left alone.** `atlas setup` makes a new token, and an app on the old
  one is signed out. So the script runs it only for a profile with neither `client.json` nor a
  token. A self-hosted `client.json` is kept; only its address changes if `--port` does. A
  `client.json` that points at another server (an Esoteria sign-in) is kept, and the script says
  how to connect the app instead.
- **The profile gets its own Vault key, once** (ESO-620). The engine reads `ATLAS_VAULT_KEY`
  from its environment, which a server's systemd fills from `/etc/atlas/keys.env`; a profile
  without one can't seal the user's own AI key, a pasted Claude token or a saved login. So the
  script writes 32 random bytes to the profile's own key file, `keys.env` (0600), the first time
  it holds no Vault key, and never rewrites it: a new key would leave everything sealed under the
  old one shut. The systemd unit reads that file (`EnvironmentFile`). launchd has no such
  setting, so the LaunchAgent runs `/bin/sh`, which sources `keys.env` and then `exec`s
  `atlas serve`: launchd still holds the engine's own process, so stopping and restarting it work
  as before. **The plist holds no secret**: `launchctl print` shows a job's environment, and
  backups and sync tools copy `~/Library/LaunchAgents`. The key stays with the data on
  `--uninstall` and goes with it on `--remove-data`. Later (2026-12-04): the script also keeps the
  IDs of Esoteria's desktop apps it is given in its environment in `keys.env`, each replacing its
  own line and no other
  (`docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md`). Later
  (2026-12-04): on a Mac the Vault key moves to the login Keychain, and the LaunchAgent's shell
  reads it from there (`docs/adr/2026-12-04-sign-in-files-are-sealed-with-the-vault-key.md`).
- **The engine is `atlas serve` on 127.0.0.1, as the server's `atlas-serve@.service` runs it**,
  under a launchd LaunchAgent on macOS (`RunAtLoad`, `KeepAlive`) and a systemd user service on
  Linux (`Restart=always`, the server unit's watchdog), so it starts at login and again when it
  stops. The service's PATH is the user's own at install time plus where Claude Code, Codex and
  Node install, so the engine finds them. The worker is left out: it runs no job a Self-hosted
  Atlas has.
- **The Mac app comes from the public download** (`Atlas-latest.dmg`, the address the gateway's
  `/download` page links). On a Mac with no Atlas app, the script installs it after checking its
  signature; `--no-app` skips it, which the app itself will pass in step 2.
- **The cloud computer stays optional.** `--cloud-computer docker` runs `atlas cloud-computer
  docker` before the engine starts
  (`docs/adr/2026-11-28-a-self-hosted-atlas-runs-its-cloud-computer-in-docker.md`). If it fails,
  the engine still runs and the script exits 9.

## Considered options

- **A Python or Go installer.** A Mac has no Python 3.12 to start from, and a binary would need
  its own release and signing. bash and curl are on every Mac and Linux computer.
- **The profile and code in one folder (`~/.atlas`).** The app reads `~/.atlas` already. But
  uninstalling would then have to pick the code out from the data, and a mistake there deletes
  what the user wrote.
- **A release tarball instead of git.** Simpler to verify, but there is no public release
  endpoint yet, and a checkout lets a developer or a test install from a branch or a folder.

## Consequences

- **The installer keeps the Mac's logs small itself** (`~/Library/Logs/Atlas/engine.log` and
  `chrome.log`): launchd doesn't rotate a log, and `newsyslog` needs root. So each service runs
  through the installer's `log-writer`, which becomes the service (launchd still holds its process)
  and moves its log aside at 5 MB, keeping three old ones: 20 MB a service at most.
- **A Linux user who logs out stops Atlas** unless linger is on; the script says how to turn it
  on. Where there is no systemd user session, the script starts Atlas itself
  (`docs/adr/2026-12-03-a-self-hosted-atlas-runs-without-systemd.md`).
- **Not proven yet on a real Mac:** launchd, the app download, and bash 3.2 with macOS's own
  tools (the tests ran under bash 3.2 with BusyBox's tools, not BSD's).
