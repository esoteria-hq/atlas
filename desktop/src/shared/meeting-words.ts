// What a meeting recording says to the rep, where main and the main window both need the words.

/** A recording can't start without the microphone: where to allow it, on this computer. */
export const micNeeded = (platform: string): string =>
  platform === "win32"
    ? "Atlas needs your microphone to record. Turn on microphone access for Atlas in Settings → Privacy & security → Microphone, then try again."
    : "Atlas needs your microphone to record. Allow Atlas in System Settings → Privacy & Security → Microphone, then try again.";

/** Said once a recording starts: the capsule then closes, and the menu bar (Windows: the tray
 * icon) keeps its clock and Stop (old Atlas meeting-detector.ts). */
export const recordingFrom = (platform: string): string =>
  `Recording. Stop from the ${platform === "win32" ? "tray icon" : "menu bar"}.`;
