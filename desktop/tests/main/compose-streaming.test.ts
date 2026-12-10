// Main-process tests for live Compose token streaming and parked CaptureRing reuse.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CaptureRing, RING_PAGE } from "../../src/main/compose/capture-ring";
import { HEARD_MS } from "../../src/main/compose/controller";
import { HOLD_MS as STATUS_HOLD_MS } from "../../src/shared/status-line";
import { composeHarness } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

async function press(compose: Harness, words: string): Promise<void> {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

describe("live Compose token streaming", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("streams message.delta chunks live into the capsule answer sheet", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");

    compose.engine.send("message.delta", { text: "Thursday " });
    expect(compose.capsule.view).toEqual({
      kind: "answer",
      text: "Thursday ",
      insertable: false,
      line: null,
      streaming: true,
    });

    compose.engine.send("message.delta", { text: "works for me." });
    expect(compose.capsule.view).toEqual({
      kind: "answer",
      text: "Thursday works for me.",
      insertable: false,
      line: null,
      streaming: true,
    });
  });

  it("keeps the streaming sheet visible when heard or status-line timers fire", async () => {
    const compose = composeHarness();
    await press(compose, "summarize this thread");

    compose.engine.send("status_line.set", { text: "Reading the thread" });
    compose.engine.send("status_line.cleared", {});
    compose.engine.send("message.delta", { text: "Three items " });

    await vi.advanceTimersByTimeAsync(Math.max(HEARD_MS, STATUS_HOLD_MS) + 50);

    expect(compose.capsule.view).toEqual({
      kind: "answer",
      text: "Three items ",
      insertable: false,
      line: null,
      streaming: true,
    });
  });

  it("drops the preview back to working on message.retract and omits instant if unstreamed after", async () => {
    const compose = composeHarness();
    await press(compose, "check my calendar");

    compose.engine.send("status_line.set", { text: "Checking your calendar" });
    compose.engine.send("message.delta", { text: "Let me look" });
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "Let me look",
      streaming: true,
    });

    compose.engine.send("message.retract", { text: "Let me look" });
    expect(compose.capsule.view).toEqual({
      kind: "working",
      going: true,
      line: "Checking your calendar…",
    });

    compose.engine.answer("You are free at 3pm.");
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "You are free at 3pm.",
    });
    expect(compose.capsule.view).not.toHaveProperty("instant");
    expect(compose.capsule.view).not.toHaveProperty("streaming");
  });

  it("marks the finished answer instant when tokens were streamed live", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");

    compose.engine.send("message.delta", { text: "Thursday " });
    compose.engine.send("message.delta", { text: "works." });
    compose.engine.answer("Thursday works.");

    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "Thursday works.",
      insertable: true,
      app: "Google Chrome",
      instant: true,
    });
    expect(compose.capsule.view).not.toHaveProperty("streaming");
  });

  it("cancels the run and closes the capsule on Esc mid-stream", async () => {
    const compose = composeHarness();
    await press(compose, "draft an update");

    compose.engine.send("message.delta", { text: "Drafting now" });
    expect(compose.capsule.view).toMatchObject({
      kind: "answer",
      text: "Drafting now",
      streaming: true,
    });
    expect(compose.escape.armed).toBe(true);

    compose.escape.press();

    expect(compose.engine.interrupted).toEqual(["compose-1"]);
    expect(compose.capsule.cues).toContain("cancel");
    expect(compose.capsule.view).toEqual({ kind: "hidden" });

    compose.engine.send("message.delta", { text: " ignored" });
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("cancels the run and closes the capsule on closePressed mid-stream", async () => {
    const compose = composeHarness();
    await press(compose, "draft an update");

    compose.engine.send("message.delta", { text: "Partial words" });
    compose.controller.closePressed();

    expect(compose.engine.interrupted).toEqual(["compose-1"]);
    expect(compose.capsule.cues).toContain("cancel");
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });
});

class ParkedFakeRingWindow {
  readonly opacities: number[] = [];
  readonly boundsHistory: { x: number; y: number; width: number; height: number }[] = [];
  showCount = 0;
  hideCount = 0;
  destroyed = false;

  constructor(initial: { x: number; y: number; width: number; height: number }) {
    this.boundsHistory.push(initial);
  }

  setOpacity = (value: number) => {
    this.opacities.push(value);
  };
  setBounds = (bounds: { x: number; y: number; width: number; height: number }) => {
    this.boundsHistory.push(bounds);
  };
  hide = () => {
    this.hideCount += 1;
  };
  showInactive = () => {
    this.showCount += 1;
  };
  destroy = () => {
    this.destroyed = true;
  };
  isDestroyed = () => this.destroyed;
}

describe("parked CaptureRing window reuse", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("creates one window lazily, parks after fade, and reuses it with updated bounds", async () => {
    const windows: ParkedFakeRingWindow[] = [];
    const captureRing = new CaptureRing({
      createWindow: (bounds) => {
        const win = new ParkedFakeRingWindow(bounds);
        windows.push(win);
        return win;
      },
    });

    const first = { x: 100, y: 50, width: 800, height: 600 };
    const second = { x: 300, y: 120, width: 640, height: 480 };

    captureRing.show(first);
    await vi.advanceTimersByTimeAsync(900);

    expect(windows).toHaveLength(1);
    expect(windows[0]?.destroyed).toBe(false);
    expect(windows[0]?.hideCount).toBe(1);
    expect(windows[0]?.opacities.at(-1)).toBe(0);

    captureRing.show(second);

    expect(windows).toHaveLength(1);
    expect(windows[0]?.boundsHistory).toEqual([first, second]);
    expect(windows[0]?.opacities.at(-1)).toBe(1);
    expect(windows[0]?.showCount).toBe(2);
  });

  it("recreates the window if destroyed externally and destroys on dispose()", () => {
    const windows: ParkedFakeRingWindow[] = [];
    const captureRing = new CaptureRing({
      createWindow: (bounds) => {
        const win = new ParkedFakeRingWindow(bounds);
        windows.push(win);
        return win;
      },
    });

    captureRing.show({ x: 0, y: 0, width: 400, height: 300 });
    windows[0]?.destroy();
    captureRing.show({ x: 50, y: 50, width: 500, height: 400 });

    expect(windows).toHaveLength(2);
    expect(windows[1]?.destroyed).toBe(false);

    (captureRing as unknown as { dispose(): void }).dispose();
    expect(windows[1]?.destroyed).toBe(true);
  });

  it("keeps RING_PAGE at steady opacity without a one-shot CSS fade animation", () => {
    expect(RING_PAGE).not.toContain("@keyframes ring");
    expect(RING_PAGE).not.toContain("animation:");
  });
});
