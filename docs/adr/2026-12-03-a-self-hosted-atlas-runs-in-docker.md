# A self-hosted Atlas runs in Docker

Status: accepted (2026-12-03). Its `atlas-connect` is `atlas connect` and a connect code since
`docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md`.

Atlas is going open source, and a Self-hosted Atlas should run wherever Docker runs: a home
server, a NAS, a cloud server, any Linux, Mac or Windows computer with Docker. The installer
(`docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md`) fetches code and packages
onto the computer and keeps the engine running with launchd, systemd or its own loop
(`docs/adr/2026-12-03-a-self-hosted-atlas-runs-without-systemd.md`). Docker users expect an image
that holds the code, a volume that holds their data, and one `docker run`. Hermes Agent's image
works that way: nothing of the user's in the image, all of it in one mounted folder.

```sh
docker run -d --name atlas --restart unless-stopped --cap-add=SYS_ADMIN --stop-timeout 120 \
  -p 127.0.0.1:8700:8700 -v atlas-data:/data ghcr.io/esoteria-hq/atlas
docker exec atlas atlas-connect
```

## Decision

- **One image, `ghcr.io/esoteria-hq/atlas`, for linux/amd64 and linux/arm64**, built from the
  root `Dockerfile` on Python 3.12 and Debian trixie, each base pinned by its multi-arch digest.
  The code is the checkout's, synced with uv from the lockfiles as the installer syncs it.
- **The image holds no user data.** HOME is `/data` and ATLAS_HOME `/data/atlas`, both in the
  volume, so the profile, its Vault key (`keys.env`), its token and a Claude Code or Codex the user
  installs in the container (`~/.local/bin`, where the engine looks) stay when the container goes.
  Upgrading is a new container from a new image on the same volume.
- **The user's documents are a mount of their own at `/documents`**, outside the volume, named to
  the engine by `ATLAS_DOCUMENTS` (`paths.mounted_documents`) and made in the image for Atlas's
  user, so it can be read-only (`-v "$HOME/Documents:/documents:ro"`). A mount inside the volume
  makes Docker create the folders above it as root, and Atlas's user can't make its profile there:
  a first start with documents at `/data/atlas/documents` failed on every restart (measured
  2026-12-03). The start stops at once with the fix when the profile's folder isn't its own.
- **The first start uses the installer's own steps.** `scripts/docker/start.sh` reads
  `scripts/install.sh` for its functions (its last line runs nothing when read with `.`), so the
  profile, its token and its Vault key are made exactly as the installer makes them, and a later
  start keeps them.
- **The engine is the container's main process.** tini is the first process: it reaps what Chrome
  leaves and passes `docker stop` on to the whole group. The start script then becomes
  `atlas serve` on port 8700 on every address inside the container; `-p` decides who reaches it,
  and the README's command publishes it on 127.0.0.1 only. When the engine stops, the container
  stops and Docker's restart policy starts it again. `--stop-timeout 120` gives a stopping engine
  the time the installer's units give it.
- **Atlas's Chrome runs in the same container**, as the installer's service runs it
  (`cloud-computer serve --this-computer`), run again two seconds after it stops. It is Debian's
  Chromium on both chips: Chrome for Testing has no ARM64 Linux build, and one Chrome is one path
  to keep up.
- **The README's command gives the container `--cap-add=SYS_ADMIN`**, which Chrome's sandbox needs
  there: Docker's default seccomp profile refuses the namespaces the sandbox makes unless the
  container has that capability. Docker gives the capability to root alone, and nothing in the
  container runs as root or can become root (no program in the image keeps a setuid bit), so
  Atlas's processes hold no capability at all (measured: `CapEff` 0 for tini, the engine and the
  Chrome service). Docker's seccomp filter stays on for everything else.
- **Without it Atlas still runs, and says it can't browse.** The start tries Chrome once, as the
  installer does; when the sandbox stops it, the engine browses nowhere (`atlas chrome off`) and
  the Health line says "Atlas can't browse here: its container stops Chrome's sandbox", its Copy
  command the README's command with the capability. It is never the installer's `curl` line,
  which on a Docker host would install a second Atlas.
- **Atlas runs as the image's user, `atlas` (uid 1000).** The engine names its profile by its
  Linux user, so a container started with `--user` and a uid the image has no name for stops at
  once with how to give a mounted folder to uid 1000.
- **`atlas-connect` prints what connects the app.** `docker exec atlas atlas-connect` prints one
  line to paste in a terminal on the computer with the Atlas app; it writes that computer's
  `~/.atlas/client.json` (private, 0600 in a 0700 folder) with the profile's own token, so an app
  already connected stays connected. `--address` names how another computer reaches the engine;
  an `http` address that isn't this computer's gets a warning that the token and everything
  Atlas shows cross the network unencrypted, so it belongs on a private network or a VPN, and
  across the internet behind HTTPS. The app has no screen of its own for this.
- **The Agent SDK's copy of Claude Code is left out** (384 MB): Atlas runs only the user's own
  (`claude_subscription.users_claude`).
- **CI builds it, and a release publishes it.** A pull request that touches the image builds each
  chip on its own GitHub machine and starts it once (`scripts/docker/smoke.sh`), with no login and
  no push (`docker-image.yml`). The engine's own published release, tagged exactly `v<version>`
  on main, does the same, pushes each chip by digest, and publishes both under the version's tag
  and `latest`, unless it is a prerelease (`docker-release.yml`). A desktop release
  (`desktop-v<version>`) never starts it.

## Considered options

- **Run the installer in the container on its first start.** It fetches the code and installs the
  packages at run time, so what runs wouldn't be what the image holds, and a new image wouldn't
  bring new code.
- **A supervisor (s6-overlay, as Hermes uses, or supervisord).** Hermes runs many services; Atlas
  runs two, and with the engine as the main process Docker itself sees it stop and restarts it.
- **`--security-opt seccomp=unconfined` as the default.** Chrome's sandbox starts with it too, but
  it lifts Docker's syscall filter from every process in the container. The start's words still
  name it as the other way.
- **A seccomp profile of Atlas's own that allows only the namespace calls.** The narrowest, but
  it is a file the user must download and name, and the command is no longer one line.
- **`--no-sandbox`.** Atlas never browses without Chrome's sandbox
  (`docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`).
- **A root entrypoint that becomes the folder owner's uid (PUID and PGID, as many NAS images
  do).** Any host folder would work as it is, at the price of a step that runs as root. A named
  volume, or a folder given to uid 1000, works without it.
- **`atlas setup` in the container as the connect step.** It makes a new token, which signs out
  every app already connected, and its words are about the computer it runs on.

## Consequences

- **The image is 634 MB to download and 2.0 GB on disk (linux/amd64, measured 2026-12-03).**
  Chromium with the Mesa libraries it depends on is about 0.8 GB, the engine's and the Chrome
  service's Python environments about 1.0 GB, 226 MB of it bytecode compiled at build, which saves
  about 1.7 s on every start (6.8 to 7.4 s against 8.4 to 8.8 s to the first answer on a busy x64
  host).
- **Take over can't show Atlas's Chrome:** the container has no screen, and the service refuses
  it in words.
- **A pull request that changes only the engine doesn't build the image.** A change that breaks
  it, such as a new program the engine needs, shows at the next release's build.
- **Not proven yet:** an arm64 build (all its Python packages have arm64 wheels and Debian
  publishes the same Chromium for arm64, but this host has no emulator, so CI's arm64 job is the
  first build); the release workflow, which only a release runs; Docker Desktop on a Mac or
  Windows; an app on another computer, and sign-ins that return to the engine's address from
  there; and the Claude and ChatGPT plans with Claude Code or Codex installed in the container.
