// Where an announcement for a screen reader goes, said while focus stays in the user's app.

/** A Mac's helper posts an announcement VoiceOver says whatever has focus; Narrator speaks only
 * what the focused window raises, so on Windows the main window's live region says the words. */
export function announcer(
  platform: NodeJS.Platform,
  to: { helper: (words: string) => void; mainWindow: (words: string) => void },
): (words: string) => void {
  return platform === "darwin" ? to.helper : to.mainWindow;
}
