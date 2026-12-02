// What a window stored just before Atlas quits (the update card's Later, pressed a second before)
// reaches the disk on each quit that emits Electron's quit events: a normal quit, which starts at
// before-quit, and Restart to update, whose updater closes the windows before will-quit.
import { describe, expect, it } from "vitest";
import { writeStoredOnQuit } from "../../src/main/stored-on-quit";

type QuitEvent = "before-quit" | "will-quit";

/** Electron's quit events, and Chromium's localStorage: what a page stored waits to be written. */
class FakeAtlas {
  readonly listeners = new Map<QuitEvent, (() => void)[]>();
  waiting: string[] = [];
  onDisk: string[] = [];

  constructor() {
    writeStoredOnQuit({
      beforeQuit: (listener) => this.listen("before-quit", listener),
      willQuit: (listener) => this.listen("will-quit", listener),
      flush: () => {
        this.onDisk.push(...this.waiting);
        this.waiting = [];
      },
    });
  }

  private listen(event: QuitEvent, listener: () => void): void {
    this.listeners.set(event, [...(this.listeners.get(event) ?? []), listener]);
  }

  emit(event: QuitEvent): void {
    for (const listener of this.listeners.get(event) ?? []) listener();
  }
}

describe("writeStoredOnQuit", () => {
  it("nothing is written before a quit starts", () => {
    const atlas = new FakeAtlas();
    atlas.waiting.push("later");
    expect(atlas.onDisk).toEqual([]);
  });

  it("a normal quit writes what the window stored as it starts", () => {
    const atlas = new FakeAtlas();
    atlas.waiting.push("later");
    atlas.emit("before-quit");
    expect(atlas.onDisk).toEqual(["later"]);
  });

  it("Restart to update writes what the windows stored as they closed", () => {
    const atlas = new FakeAtlas();
    atlas.emit("before-quit");
    // The updater closes the windows after before-quit; what they store closing is written last.
    atlas.waiting.push("closing");
    atlas.emit("will-quit");
    expect(atlas.onDisk).toEqual(["closing"]);
  });
});
