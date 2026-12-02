// Reaching a page of the run's app over DevTools while the app may be starting or reopening: a
// first launch's Next on "Setting up Atlas on this Mac" quits and relaunches it on the same port.
import { setTimeout as sleep } from "node:timers/promises";

const STARTING = /ECONNREFUSED|ECONNRESET/;

/** The app's browser and the page `find` picks in it. While the app refuses or resets the
 * connection, or is up without that page yet, tries again `pauseMs` apart until `timeoutMs` has
 * passed, then throws the last reason (`missing` when the page never showed). Any other error
 * throws at once. Only connecting and finding repeat: what the caller does with the page runs
 * once. */
export async function openAppPage({ connect, find, missing, timeoutMs, now = Date.now, pause = sleep, pauseMs = 250 }) {
  const until = now() + timeoutMs;
  for (;;) {
    let reason;
    try {
      const browser = await connect();
      const page = find(browser);
      if (page) return { browser, page };
      await browser.close();
      reason = new Error(missing);
    } catch (error) {
      if (!STARTING.test(String(error?.message))) throw error;
      reason = error;
    }
    if (now() >= until) throw reason;
    await pause(pauseMs);
  }
}
