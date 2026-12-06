// What a meeting recording says to the user, where main and the main window both need the words.

export const micNeeded = (platform: string): string =>
  platform === "win32"
    ? "Atlas needs your microphone to record. Turn on microphone access for Atlas in Settings → Privacy & security → Microphone, then try again."
    : "Atlas needs your microphone to record. Allow Atlas in System Settings → Privacy & Security → Microphone, then try again.";

export const recordingFrom = (platform: string): string =>
  `Recording. Stop from the ${platform === "win32" ? "tray icon" : "menu bar"}.`;
