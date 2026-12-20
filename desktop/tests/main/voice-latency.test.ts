// Zero-accuracy-loss latency checks for voice listening, Compose selection, and paste delivery.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  createElectronClipboard,
  type ElectronClipboardApi,
  type ReadableClipboardItem,
} from "../../src/main/dictate/clipboard";
import { deliver } from "../../src/main/dictate/deliver";
import { composeHarness } from "./compose-harness";
import { FakeClipboard, FakeHelper, harness } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("start-tone echo buffering when Sounds are off", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("streams Dictate audio immediately when Sounds are off instead of holding 1,200 ms", async () => {
    const quiet = harness();
    Object.assign(quiet.capsule, { soundsOn: false });
    quiet.controller.handle({ kind: "prepare" });
    await settle();
    quiet.controller.handle({ kind: "begin", latched: false });
    quiet.micLive();
    quiet.sound(50, 3000);
    expect(quiet.voice.audio).toHaveLength(1);
    quiet.controller.cancel();

    const loud = harness();
    Object.assign(loud.capsule, { soundsOn: true });
    loud.controller.handle({ kind: "prepare" });
    await settle();
    loud.controller.handle({ kind: "begin", latched: false });
    loud.micLive();
    loud.sound(50, 3000);
    expect(loud.voice.audio).toHaveLength(0);
    loud.controller.cancel();
  });

  it("streams Compose audio immediately when Sounds are off", async () => {
    const compose = composeHarness();
    Object.assign(compose.capsule, { soundsOn: false });
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.micEvent({ takeId: "press-1", kind: "live", echoCancelling: true });
    compose.controller.micEvent({
      takeId: "press-1",
      kind: "audio",
      pcm: new Int16Array(50 * 16).fill(3000).buffer,
    });
    expect(compose.voice.audio).toHaveLength(1);
    compose.controller.cancel();
  });
});

describe("Compose selection capture overlapped with STT finalization", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("starts captureSelection at key-up before voice.stop resolves and runs it only once", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Google Chrome",
      page: { title: "Q4 Notes" },
      targets: { insert: "field-1" },
    };
    const captureSelection = vi.fn(async () => "Selected paragraph");
    compose.helper.captureSelection = captureSelection;
    let finishVoice: (words: string) => void = () => {};
    compose.voice.final = () =>
      new Promise<string>((resolve) => {
        finishVoice = resolve;
      });

    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(captureSelection).toHaveBeenCalledOnce();
    expect(captureSelection).toHaveBeenCalledWith("field-1");
    expect(compose.engine.presses).toEqual([]);

    finishVoice("Summarize this");
    await settle();

    expect(captureSelection).toHaveBeenCalledOnce();
    expect(compose.engine.presses[0]?.screen.selection).toBe("Selected paragraph");
  });

  it("does not invoke captureSelection a second time when key-up capture finds no selection", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Google Chrome",
      page: { title: "Q4 Notes" },
      targets: { insert: "field-1" },
    };
    const captureSelection = vi.fn(async () => undefined);
    compose.helper.captureSelection = captureSelection;
    compose.voice.final = async () => "Draft a reply";

    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();

    expect(captureSelection).toHaveBeenCalledOnce();
    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.presses[0]?.screen.selection).toBeNull();
  });

  it("skips captureSelection if Esc cancels before captureScreen finishes", async () => {
    const compose = composeHarness();
    let finishScreen: () => void = () => {};
    compose.helper.captureScreen = () =>
      new Promise((resolve) => {
        finishScreen = () =>
          resolve({
            app: "Google Chrome",
            page: { title: "Q4 Notes" },
            targets: { insert: "field-1" },
          });
      });
    const captureSelection = vi.fn(async () => "Too late");
    compose.helper.captureSelection = captureSelection;
    compose.voice.final = () => new Promise<string>(() => {});

    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();

    compose.escape.press();
    finishScreen();
    await settle();

    expect(captureSelection).not.toHaveBeenCalled();
  });
});

describe("clipboard snapshot parallelism and back-to-back paste restore", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("snapshots all clipboard items and MIME types concurrently", async () => {
    const started: string[] = [];
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const item = (
      label: string,
      values: Record<string, string>,
    ): ReadableClipboardItem<string> => ({
      types: Object.keys(values),
      getType: async (type) => {
        started.push(`${label}:${type}`);
        await gate;
        return values[type] ?? "";
      },
    });
    const written: ReadableClipboardItem<string>[][] = [];
    const api: ElectronClipboardApi<string, ReadableClipboardItem<string>> = {
      read: async () => [
        item("first", { "text/plain": "a", "text/html": "<p>a</p>" }),
        item("second", { "text/plain": "b", "text/html": "<p>b</p>" }),
      ],
      readText: async () => "a",
      writeText: async () => {},
      write: async (items) => {
        written.push(items);
      },
      clear: () => {},
    };
    const makeItem = (data: Record<string, string>): ReadableClipboardItem<string> => ({
      types: Object.keys(data),
      getType: async (type) => data[type] ?? "",
    });
    const clipboard = createElectronClipboard(api, makeItem);

    const pending = clipboard.snapshot();
    await Promise.resolve();
    expect(started).toEqual([
      "first:text/plain",
      "first:text/html",
      "second:text/plain",
      "second:text/html",
    ]);

    release();
    const saved = await pending;
    await clipboard.restore(saved);
    expect(written).toHaveLength(1);
    expect(written[0]).toHaveLength(2);
  });

  it("preserves the user's original clipboard across back-to-back pastes within the settle window", async () => {
    const clipboard = new FakeClipboard();
    clipboard.text = "user's real clipboard";
    const helper = new FakeHelper();
    helper.insertResult = "not_insertable";

    const first = await deliver({
      text: "first take",
      appAtStart: "Mail",
      helper,
      clipboard,
      active: () => true,
    });
    expect(first).toEqual({ outcome: "pasted" });
    expect(clipboard.text).toBe("first take");

    await vi.advanceTimersByTimeAsync(100);
    const second = await deliver({
      text: "second take",
      appAtStart: "Mail",
      helper,
      clipboard,
      active: () => true,
    });
    expect(second).toEqual({ outcome: "pasted" });
    expect(clipboard.text).toBe("second take");

    await vi.advanceTimersByTimeAsync(200);
    expect(clipboard.text).toBe("second take");

    await vi.advanceTimersByTimeAsync(100);
    expect(clipboard.text).toBe("user's real clipboard");
  });

  it("keeps a new user copy made between back-to-back pastes", async () => {
    const clipboard = new FakeClipboard();
    clipboard.text = "original";
    const helper = new FakeHelper();
    helper.insertResult = "not_insertable";

    await deliver({
      text: "first take",
      appAtStart: "Mail",
      helper,
      clipboard,
      active: () => true,
    });
    await vi.advanceTimersByTimeAsync(100);
    clipboard.text = "user's new copy";

    await deliver({
      text: "second take",
      appAtStart: "Mail",
      helper,
      clipboard,
      active: () => true,
    });
    await vi.advanceTimersByTimeAsync(300);
    expect(clipboard.text).toBe("user's new copy");
  });

  it("holds clipboard restore for 1,200 ms in Chromium browsers so async paste finishes reading", async () => {
    const clipboard = new FakeClipboard();
    clipboard.text = "original clipboard";
    const helper = new FakeHelper();
    helper.apps = ["Google Chrome"];
    helper.insertResult = "not_insertable";

    const result = await deliver({
      text: "dictated in chrome",
      appAtStart: "Google Chrome",
      helper,
      clipboard,
      active: () => true,
    });
    expect(result).toEqual({ outcome: "pasted" });
    expect(clipboard.text).toBe("dictated in chrome");

    await vi.advanceTimersByTimeAsync(300);
    expect(clipboard.text).toBe("dictated in chrome");

    await vi.advanceTimersByTimeAsync(850);
    expect(clipboard.text).toBe("dictated in chrome");

    await vi.advanceTimersByTimeAsync(50);
    expect(clipboard.text).toBe("original clipboard");
  });
});

describe("adaptive paste-first delivery skips repeated AX failures", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("skips insertText and overlaps frontmost with clipboard snapshot after an app falls back to paste", async () => {
    const clipboard = new FakeClipboard();
    clipboard.text = "user clipboard";
    const helper = new FakeHelper();
    helper.apps = ["Orca"];
    helper.insertResult = "not_insertable";

    const first = await deliver({
      text: "first take",
      appAtStart: "Orca",
      helper,
      clipboard,
      active: () => true,
    });
    expect(first).toEqual({ outcome: "pasted" });
    expect(helper.inserted).toEqual(["first take"]);
    await vi.advanceTimersByTimeAsync(300);

    // On take 2 in Orca, frontmost and snapshot start concurrently without calling insertText.
    const started: string[] = [];
    let releaseGate: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      releaseGate = resolve;
    });
    helper.frontmost = async () => {
      started.push("frontmost");
      await gate;
      return { app: "Orca" };
    };
    const origSnapshot = clipboard.snapshot;
    clipboard.snapshot = async () => {
      started.push("snapshot");
      await gate;
      return origSnapshot();
    };

    const pending = deliver({
      text: "second take",
      appAtStart: "Orca",
      helper,
      clipboard,
      active: () => true,
    });
    await Promise.resolve();
    expect(started).toEqual(["frontmost", "snapshot"]);

    releaseGate();
    const second = await pending;
    expect(second).toEqual({ outcome: "pasted" });
    expect(helper.inserted).toEqual(["first take"]);
    expect(helper.pastes).toBe(2);
    await vi.advanceTimersByTimeAsync(300);
    expect(clipboard.text).toBe("user clipboard");
  });

  it("keeps direct Accessibility typing for apps where insertText succeeds", async () => {
    const clipboard = new FakeClipboard();
    const helper = new FakeHelper();
    helper.apps = ["Mail"];
    helper.insertResult = "typed";

    const first = await deliver({
      text: "one",
      appAtStart: "Mail",
      helper,
      clipboard,
      active: () => true,
    });
    const second = await deliver({
      text: "two",
      appAtStart: "Mail",
      helper,
      clipboard,
      active: () => true,
    });

    expect(first).toEqual({ outcome: "typed" });
    expect(second).toEqual({ outcome: "typed" });
    expect(helper.inserted).toEqual(["one", "two"]);
    expect(helper.pastes).toBe(0);
  });

  it("still leaves text on the clipboard if the user switches away from a paste-preferred app", async () => {
    const clipboard = new FakeClipboard();
    const helper = new FakeHelper();
    helper.apps = ["Orca"];
    helper.insertResult = "not_insertable";

    await deliver({
      text: "first",
      appAtStart: "Orca",
      helper,
      clipboard,
      active: () => true,
    });
    await vi.advanceTimersByTimeAsync(300);

    helper.apps = ["Slack"];
    const switched = await deliver({
      text: "second",
      appAtStart: "Orca",
      helper,
      clipboard,
      active: () => true,
    });
    expect(switched).toEqual({ outcome: "left_on_clipboard", notice: "Copied. Press ⌘V." });
    expect(helper.pastes).toBe(1);
    expect(clipboard.text).toBe("second");
  });

  it("forgets paste-preferred when a later paste fails so the next take tries insertText again", async () => {
    const clipboard = new FakeClipboard();
    const helper = new FakeHelper();
    helper.apps = ["Orca"];
    helper.insertResult = "not_insertable";

    await deliver({
      text: "first",
      appAtStart: "Orca",
      helper,
      clipboard,
      active: () => true,
    });
    await vi.advanceTimersByTimeAsync(300);

    helper.pasteWorks = false;
    const failed = await deliver({
      text: "second",
      appAtStart: "Orca",
      helper,
      clipboard,
      active: () => true,
    });
    expect(failed).toEqual({ outcome: "left_on_clipboard", notice: "Copied. Press ⌘V." });

    helper.pasteWorks = true;
    helper.insertResult = "typed";
    const recovered = await deliver({
      text: "third",
      appAtStart: "Orca",
      helper,
      clipboard,
      active: () => true,
    });
    expect(recovered).toEqual({ outcome: "typed" });
    expect(helper.inserted).toEqual(["first", "third"]);
  });
});
