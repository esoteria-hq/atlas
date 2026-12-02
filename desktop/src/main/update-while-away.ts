// Installing a downloaded update while the user is away, as Grok Bot does: only with the screen
// locked and the computer idle ten minutes, through the same guarded install as Restart to update
// (docs/adr/2026-11-02-a-ready-update-installs-while-the-user-is-away.md).

/** How long the computer must be idle, besides locked, before an update installs by itself. */
export const AWAY_SECONDS = 600;
const LOOK_EVERY_MS = 60_000;

export interface Away {
  locked: boolean;
  idleSeconds: number;
}

/** Looks once a minute; installs when `ready` and the user is `away`. `install` answers null once
 * the install is under way, else why not (Dictate or Compose open, a recording, Device work), and
 * the next minute tries again. Returns the stop. */
export function installWhileAway({
  ready,
  away,
  install,
}: {
  ready: () => boolean;
  away: () => Away;
  install: () => Promise<string | null>;
}): () => void {
  let installing = false;
  const look = async () => {
    if (installing || !ready()) return;
    const { locked, idleSeconds } = away();
    if (!locked || idleSeconds < AWAY_SECONDS) return;
    installing = true;
    try {
      await install();
    } finally {
      installing = false;
    }
  };
  const timer = setInterval(() => void look(), LOOK_EVERY_MS);
  return () => clearInterval(timer);
}
