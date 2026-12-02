// Whether this computer has a network, watched so the device line is checked, and Compose's chat
// socket dials at once, each time it comes back: Electron's main process has `net.isOnline()` but
// no event for it, so it is read on a timer.

/** How often the network is read; a read is a flag, so it costs nothing. */
export const ONLINE_EVERY_MS = 5_000;

/** Reads the network every ONLINE_EVERY_MS; `cameBack` hears each time it is up after being down. */
export function watchOnline(ports: { isOnline(): boolean; cameBack(): void }): { stop(): void } {
  let was = ports.isOnline();
  const timer = setInterval(() => {
    const now = ports.isOnline();
    if (now && !was) ports.cameBack();
    was = now;
  }, ONLINE_EVERY_MS);
  return { stop: () => clearInterval(timer) };
}
