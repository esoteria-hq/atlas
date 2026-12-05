// What the windows stored (localStorage) is written to disk as Atlas quits: Chromium writes it a
// little after the page does, and `flushStorageData` returns before the write is done, so it starts
// at both quit events. A Windows shutdown or logout emits neither (Electron's docs).

export interface StoredOnQuitPorts {
  beforeQuit(listener: () => void): void;
  willQuit(listener: () => void): void;
  flush(): void;
}

export function writeStoredOnQuit(ports: StoredOnQuitPorts): void {
  ports.beforeQuit(ports.flush);
  ports.willQuit(ports.flush);
}
