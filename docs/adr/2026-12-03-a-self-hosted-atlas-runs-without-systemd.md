# A self-hosted Atlas runs without systemd

Status: accepted (2026-12-03).

The installer kept the engine and Atlas's Chrome running with a systemd user service on Linux
(`docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md`). Where a login has no
systemd user session, it stopped with exit 8: a Docker container, WSL without systemd, a
distribution with another init, or `su` to another user. Atlas is going public to reach as many
Linux users as it can, and those are common places to try it.

## Decision

- **A usable systemd user session is one whose manager answers**: `systemctl` is on PATH and
  `systemctl --user is-system-running` says running, degraded, starting or initializing. Where
  `XDG_RUNTIME_DIR` is unset but `/run/user/<uid>` is the user's, the installer uses it first, as
  Hermes Agent does for `su` and `sudo -u`. Where the manager answers, nothing changes. A user bus
  socket isn't required: `systemctl --user` reaches the manager without one, and Debian without
  `dbus-user-session` works today.
- **Without one, the installer starts Atlas itself.** It writes each service as a small script in
  its folder (`services/engine`, `services/chrome`) that runs the same command as its unit and runs
  it again two seconds after it stops, as `Restart=always` does. `atlas-service start` starts each
  that isn't running in a session of its own (`setsid`), so it outlives the installer, its terminal
  and the app that ran it. Its process id goes in `run/`, its output in `logs/` through the Mac's
  `log-writer`, so each log stays within 20 MB (five, and three old ones) across every restart. `atlas-service stop` sends TERM to the whole session and KILL after 130
  seconds, the unit's stop time. A process id is Atlas's only while `/proc/<id>/cmdline` names its
  script, so a number left from before a reboot never stops another program.
- **At login, where a desktop runs login entries**, `~/.config/autostart/ai.esoteria.atlas.engine.desktop`
  runs `atlas-service start`. Elsewhere nothing starts Atlas after a restart, and the next steps
  say so with the command to run. On WSL they also say how to turn systemd on, which a rerun then
  uses.
- **A rerun reads what is there.** It restarts the processes; once systemd works it stops them and
  removes the script, the folder and the login entry before setting up the units; once systemd
  is gone it removes the units it can no longer reach, so a systemd that comes back never starts
  a second Atlas. `--uninstall` stops the processes and removes the login entry with the folder.
- **No new step or exit code.** The services start under the `service` and `chrome` steps, and the
  app's first launch and its engine updates read the same lines.
- **In a container, Chrome's sandbox is the container's to allow.** Docker's defaults stop every
  Chrome's sandbox, Google Chrome's setuid one included, and inside a container the host's
  AppArmor setting doesn't decide (measured 2026-12-03 on an Ubuntu host with it on:
  `--cap-add=SYS_ADMIN` or `--security-opt seccomp=unconfined` let Google Chrome start sandboxed
  and let the user make namespaces). So in a container (`/.dockerenv`, `/run/.containerenv`) the
  installer still tries each Chrome, fetches Chrome for Testing when none is installed, and when
  the sandbox stops one it exits 10 naming those container settings, never telling the user to
  install a Chrome they have.
- **On ARM64 Linux, the computer's own Chrome.** Chrome for Testing has no ARM64 Linux build, so
  Atlas's Chrome uses an installed Google Chrome or Chromium that starts, never a snap's, as it
  already did. With none, the installer still installs Atlas and exits 10 with how to get one on
  that distribution: Debian and Raspberry Pi OS `sudo apt install chromium`; Ubuntu, whose
  Chromium is a snap, Google Chrome's arm64 package, which Google publishes now (checked
  2026-12-03); another distribution its package manager, with no command.

## Considered options

- **Keep failing with exit 8 and say to turn systemd on.** WSL can, but Docker and most
  containers can't, and a user trying Atlas there would go no further.
- **A supervisor of our own, or a dependency such as supervisord or runit.** Each is another
  program to install and keep up. A shell loop restarts the engine as systemd would, and the
  installer already owns start, update and removal.
- **A line in `~/.profile` or `~/.bashrc` to start Atlas.** It runs in every shell and changes the
  user's own files; a login entry is one file of Atlas's own, and the next steps name the command.
- **`--no-sandbox` for Chrome in a container**, as many Docker images do. Atlas browses pages
  nobody checked and never turns the sandbox off
  (`docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`).

## Consequences

- **Nothing restarts Atlas after a reboot in a container or on WSL without systemd** until the
  user runs `atlas-service start` or the installer again.
- **A crash loop runs forever**, two seconds apart, with no start limit; its log keeps the newest
  20 MB of what it said.
- **Giving a container `SYS_ADMIN` or no seccomp filter weakens its isolation.** The installer
  names the settings and leaves the choice to the user.
- **Proven in Docker only** (Ubuntu 24.04 with systemd installed but not running, x64). WSL, a
  non-systemd distribution's desktop login, and ARM64 ran only on the installer's tests.
