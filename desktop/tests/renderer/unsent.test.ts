// Unsent words show at once and are saved once typing pauses, a box at a time, or at once when
// the rep leaves the box, the window hides, or Atlas restarts to update.
// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DraftBridge } from "../../src/preload/drafts";
import { SAVE_PAUSE_MS, createUnsent, saveTextOnLeave } from "../../src/renderer/store/unsent";

function bridge() {
  const setText = vi.fn<DraftBridge["setText"]>(async () => null);
  const drafts: DraftBridge = {
    read: () => ({ drafts: {}, error: null }),
    setText,
    setFiles: async () => null,
  };
  return { drafts, setText };
}

describe("unsent words", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("saves a box's words once typing pauses, not on every key", () => {
    const { drafts, setText } = bridge();
    const unsent = createUnsent(drafts);
    for (const text of ["H", "He", "Hel", "Hello"]) {
      unsent.set("acme", text);
      vi.advanceTimersByTime(SAVE_PAUSE_MS - 1);
    }
    expect(unsent.get("acme")).toBe("Hello");
    expect(setText).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(setText).toHaveBeenCalledExactlyOnceWith("acme", "Hello");
  });

  it("waits per box: words in one never hold back another's", () => {
    const { drafts, setText } = bridge();
    const unsent = createUnsent(drafts);
    unsent.set("acme", "Hi");
    vi.advanceTimersByTime(SAVE_PAUSE_MS - 100);
    unsent.set(null, "New chat");
    vi.advanceTimersByTime(100);
    expect(setText).toHaveBeenCalledExactlyOnceWith("acme", "Hi");
    vi.advanceTimersByTime(SAVE_PAUSE_MS);
    expect(setText).toHaveBeenLastCalledWith("new", "New chat");
  });

  it("saves at once when the rep leaves the box or the window hides", () => {
    const { drafts, setText } = bridge();
    const unsent = createUnsent(drafts);
    const stop = saveTextOnLeave(unsent);
    unsent.set("acme", "Leaving");
    window.dispatchEvent(new FocusEvent("focusout"));
    expect(setText).toHaveBeenCalledExactlyOnceWith("acme", "Leaving");
    unsent.set("acme", "Hidden");
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    document.dispatchEvent(new Event("visibilitychange"));
    expect(setText).toHaveBeenLastCalledWith("acme", "Hidden");
    stop();
    vi.advanceTimersByTime(SAVE_PAUSE_MS);
    expect(setText).toHaveBeenCalledTimes(2);
  });

  it("has every word on disk before an update restart goes on", async () => {
    const { drafts, setText } = bridge();
    const unsent = createUnsent(drafts);
    unsent.set("acme", "Before the restart");
    await unsent.flush();
    expect(setText).toHaveBeenCalledExactlyOnceWith("acme", "Before the restart");
  });

  it("refuses the restart with the reason a save failed", async () => {
    const { drafts, setText } = bridge();
    setText.mockResolvedValue("Disk full");
    const unsent = createUnsent(drafts);
    unsent.set("acme", "Words");
    await expect(unsent.flush()).rejects.toThrow("Disk full");
  });
});
