// Where an announcement for a screen reader goes, said while focus stays in the user's app.
import { Notification } from "electron";

/** How long an announcement's notification shows before it's taken back, out of Notification Center
 * too. Narrator spoke one closed after 1.5 s in full and one closed after 0.2 s not always
 * (Windows 11, 2026-12-05); 5 s is about as long as Windows shows one itself. */
const NOTIFICATION_MS = 5_000;

/** How often Windows' helper is asked again whether a screen reader runs: a screen reader started
 * this long after the last ask is first heard through a notification after the next. */
const SCREEN_READER_REFRESH_MS = 10_000;

/** A Mac's helper posts an announcement VoiceOver says whatever has focus. Narrator says only what
 * the focused window raises (seen with Narrator on Windows 11, 2026-12-03: nothing from the
 * capsule, from a window behind, or from the helper's own window), and a Windows notification
 * (seen 2026-12-05: "New notification from …" with the words while Notepad had focus). So on
 * Windows the main window's live region says the words while that window has focus, and a
 * notification says them otherwise, shown only while a screen reader runs. */
export function announcer(
  platform: NodeJS.Platform,
  to: {
    helper: (words: string) => void;
    mainWindow: (words: string) => void;
    notification: (words: string) => void;
    mainWindowFocused: () => boolean;
    screenReader: () => Promise<boolean>;
  },
): (words: string) => void {
  if (platform === "darwin") return to.helper;
  if (platform !== "win32") return to.mainWindow;
  const screenReader = latestAnswer(to.screenReader, SCREEN_READER_REFRESH_MS);
  return (words) => {
    if (to.mainWindowFocused()) return to.mainWindow(words);
    void screenReader().then((on) =>
      on && !to.mainWindowFocused() ? to.notification(words) : to.mainWindow(words),
    );
  };
}

/** `ask`'s latest answer, asked now and every `everyMs` after. The helper answers one request at a
 * time, so an ask can wait behind a press's own requests; an announcement waits only for the first
 * answer, and a later ask still out leaves the one before it standing. */
function latestAnswer(ask: () => Promise<boolean>, everyMs: number): () => Promise<boolean> {
  let answer = ask();
  let asking = false;
  setInterval(() => {
    if (asking) return;
    asking = true;
    const next = ask();
    void next.then(() => {
      answer = next;
      asking = false;
    });
  }, everyMs).unref();
  return () => answer;
}

/** Says the words as a silent Windows notification with the words its title alone: Narrator says
 * "New notification from" the app's name, then the words. */
export function spokenNotification(words: string): void {
  const notification = new Notification({ title: words, silent: true });
  notification.show();
  setTimeout(() => notification.close(), NOTIFICATION_MS);
}
