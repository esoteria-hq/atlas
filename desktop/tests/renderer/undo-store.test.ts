// ⌘Z's stack (store/undo.ts): newest on top, each entry until its own deadline, named for what it
// takes back, and an older Undo still reachable after a newer one arrived.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  $undo,
  clearUndo,
  dropUndo,
  dropUndoSlot,
  pushUndo,
  runUndo,
  topUndo,
  undoMenuLabel,
} from "../../src/renderer/store/undo";
import { $heard, hear, undoHeard } from "../../src/renderer/store/voice";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(1_000_000);
});

afterEach(() => {
  clearUndo();
  $heard.set({});
  vi.useRealTimers();
});

const inSeconds = (s: number) => Date.now() + s * 1000;

describe("the undo stack", () => {
  it("undoes the newest first, then the one before it", async () => {
    const ran: string[] = [];
    pushUndo({ label: "Remove tag", until: inSeconds(30), undo: () => void ran.push("tag") });
    pushUndo({
      label: "Disconnect Gmail",
      until: inSeconds(30),
      undo: () => void ran.push("gmail"),
    });

    expect(undoMenuLabel(topUndo())).toBe("Undo Disconnect Gmail");
    expect(await runUndo()).toBe(true);
    expect(undoMenuLabel(topUndo())).toBe("Undo Remove tag");
    expect(await runUndo()).toBe(true);
    expect(ran).toEqual(["gmail", "tag"]);
    expect(await runUndo()).toBe(false);
    expect(undoMenuLabel(topUndo())).toBeNull();
  });

  it("keeps an older Undo reachable after a newer one, until its own deadline", async () => {
    const older = vi.fn();
    pushUndo({ label: "Delete Morning brief", until: inSeconds(30), undo: older });
    vi.advanceTimersByTime(10_000);
    // A newer change with a shorter window (a card's five-second yes).
    pushUndo({ label: "Approve", until: inSeconds(5), undo: vi.fn() });

    vi.advanceTimersByTime(6_000);
    expect(topUndo()?.label).toBe("Delete Morning brief");
    await runUndo();
    expect(older).toHaveBeenCalledOnce();
  });

  it("drops an entry once its deadline passes, and tells whoever listens", () => {
    const heard: number[] = [];
    const stop = $undo.listen((entries) => heard.push(entries.length));
    pushUndo({ label: "Remove tag", until: inSeconds(30), undo: vi.fn() });
    expect(heard).toEqual([1]);

    vi.advanceTimersByTime(30_000);
    expect(heard).toEqual([1, 0]);
    expect(topUndo()).toBeNull();
    stop();
  });

  it("never runs an entry past its deadline", async () => {
    const late = vi.fn();
    pushUndo({ label: "Remove tag", until: inSeconds(30), undo: late });
    expect(await runUndo(inSeconds(31))).toBe(false);
    expect(late).not.toHaveBeenCalled();
  });

  it("replaces an entry pushed again under the same key, and takes one off by key", () => {
    pushUndo({ key: "heard:a", label: "Approve", until: inSeconds(5), undo: vi.fn() });
    pushUndo({ key: "heard:a", label: "Dismiss", until: inSeconds(5), undo: vi.fn() });
    expect($undo.get().map((e) => e.label)).toEqual(["Dismiss"]);
    dropUndo("heard:a");
    expect($undo.get()).toEqual([]);
  });

  it("lets a later toast in the same slot take the earlier one's Undo off", () => {
    pushUndo({ slot: "reminder-a", label: "Set reminder", until: inSeconds(30), undo: vi.fn() });
    pushUndo({ label: "Remove tag", until: inSeconds(30), undo: vi.fn() });
    pushUndo({ slot: "reminder-a", label: "Cancel reminder", until: inSeconds(30), undo: vi.fn() });
    expect($undo.get().map((e) => e.label)).toEqual(["Remove tag", "Cancel reminder"]);
    dropUndoSlot("reminder-a");
    expect($undo.get().map((e) => e.label)).toEqual(["Remove tag"]);
  });

  it("a card's five-second yes is on the stack: ⌘Z inside the window takes it back", async () => {
    hear({ target: "card-1", verb: "approve", words: "send it", at: Date.now() });
    expect(undoMenuLabel(topUndo())).toBe("Undo Approve");
    await runUndo();
    expect($heard.get()).toEqual({});

    // Once the yes goes (its window ran out, or the card's own Undo), ⌘Z has nothing of it left.
    hear({ target: "card-2", verb: "dismiss", words: "not now", at: Date.now() });
    undoHeard("card-2");
    expect(topUndo()).toBeNull();
    hear({ target: "card-3", verb: "approve", words: "send it", at: Date.now() });
    vi.advanceTimersByTime(5_000);
    expect(topUndo()).toBeNull();
  });
});
