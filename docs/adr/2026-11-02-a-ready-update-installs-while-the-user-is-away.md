# A ready update installs while the user is away

Amends `docs/adr/2026-10-10-desktop-updates-use-signed-packages-and-independent-releases.md`,
which deferred idle and locked-screen restarts.

A downloaded desktop update used to install only when the user pressed Restart to update or quit
Atlas, so a computer could run an old build for weeks. Now it also installs by itself while the
user is away, as Grok Bot's does: once a minute the desktop looks, and installs when the update is
ready, the screen is locked and the computer has been idle ten minutes
(`desktop/src/main/update-while-away.ts`). It goes through the same install as Restart to update,
so it saves drafts first and refuses while Dictate, Compose, a meeting recording or Device work is
going; the next minute tries again. Atlas reopens on the new build.

## Considered options

- **Keep Restart and Quit only:** no surprise restarts, but builds lag, and the 14-day limit
  (`MAX_BUILD_AGE_DAYS`) would then take the window from users who never restart.
- **Idle alone, without the lock:** a user reading or watching something doesn't touch the
  keyboard; the lock says they have left.
- **A switch to turn it off:** Grok Bot has one; left out until someone needs it, since nothing
  the user is doing is interrupted.

## Consequences

- A locked computer whose Atlas restarts shows Atlas's window again when unlocked.
- Lock detection comes from the system (`powerMonitor.getSystemIdleState`); where it can't say,
  the screen is never taken as locked and nothing installs by itself.
