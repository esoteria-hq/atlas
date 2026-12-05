// Where an announcement for a screen reader goes, said while focus stays in the user's app.

/** A Mac's helper posts an announcement VoiceOver says whatever has focus. Windows' helper can't,
 * and Narrator speaks only what the focused window raises (seen with Narrator on Windows 11,
 * 2026-12-03: nothing from the capsule, from a window behind, or from the helper's own window), so
 * the main window's live region says the words, heard while Atlas's window has focus. */
export function announcer(
  platform: NodeJS.Platform,
  to: { helper: (words: string) => void; mainWindow: (words: string) => void },
): (words: string) => void {
  return platform === "darwin" ? to.helper : to.mainWindow;
}
