// What the windows stored (localStorage: the update card's Later among it) is written to disk as
// Atlas quits. Chromium writes it a little after the page does, so a quit right after a press
// could lose it. The write starts at Electron's quit events, which a normal quit (Quit Atlas, or a
// quit that installs the ready update), Restart to update (the updater closes the windows, then
// quits) and a Mac's logout or shutdown (a normal quit) all pass through. On Mac and Linux a
// SIGTERM is that normal quit too: Electron's own handler calls it, so Atlas adds none. On Windows
// a shutdown or logout emits neither event (Electron's docs), so a press just before it can be lost.
// `flushStorageData` returns before the write is done, so it starts at both events, the second
// after the windows have closed.

export interface StoredOnQuitPorts {
  /** `app.on("before-quit")`. */
  beforeQuit(listener: () => void): void;
  /** `app.on("will-quit")`. */
  willQuit(listener: () => void): void;
  /** `session.defaultSession.flushStorageData()`: the main window's session. */
  flush(): void;
}

export function writeStoredOnQuit(ports: StoredOnQuitPorts): void {
  ports.beforeQuit(ports.flush);
  ports.willQuit(ports.flush);
}
