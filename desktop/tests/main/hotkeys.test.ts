import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DictateGesture, type GestureAction, KeyGesture } from "../../src/main/hotkeys";

function pressRecorder() {
  const actions: GestureAction[] = [];
  const gesture = new DictateGesture((action) => actions.push(action));
  return { gesture, actions };
}

describe("the Dictate key gesture", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("holding past 180 ms begins a push-to-talk take, and letting go finishes it", () => {
    const { gesture, actions } = pressRecorder();

    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(180);
    gesture.handle({ event: "dictate.up", clean: true });

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: false },
      { kind: "finish" },
    ]);
  });

  it("a press's prepare carries when the key went down, on main's clock, when it is known", () => {
    const { gesture, actions } = pressRecorder();

    gesture.handle({ event: "dictate.down" }, 1234.5);
    gesture.handle({ event: "dictate.up", clean: false });
    gesture.handle({ event: "dictate.down" });

    expect(actions).toEqual([
      { kind: "prepare", at: 1234.5 },
      { kind: "abandon" },
      { kind: "prepare" },
    ]);
    expect(actions[2]).not.toHaveProperty("at");
  });

  it("a quick tap latches the take hands-free, and the next press finishes it", () => {
    const { gesture, actions } = pressRecorder();

    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(100);
    gesture.handle({ event: "dictate.up", clean: true });
    vi.advanceTimersByTime(5_000);
    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(60);
    gesture.handle({ event: "dictate.up", clean: true });

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: true },
      { kind: "finish" },
    ]);
  });

  it("fn+arrow abandons the press before any take begins", () => {
    const { gesture, actions } = pressRecorder();

    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.taint" });
    vi.advanceTimersByTime(1_000);
    gesture.handle({ event: "dictate.up", clean: false });

    expect(actions).toEqual([{ kind: "prepare" }, { kind: "abandon" }]);
  });

  it("a hold spoiled by another key cancels at once, not at release", () => {
    const { gesture, actions } = pressRecorder();

    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(400);
    gesture.handle({ event: "dictate.taint" });
    const atTaint = [...actions];
    gesture.handle({ event: "dictate.up", clean: false });

    expect(atTaint).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: false },
      { kind: "cancel" },
    ]);
    expect(actions).toEqual(atTaint);
  });

  it("a hold the helper only half saw cancels on release", () => {
    const { gesture, actions } = pressRecorder();

    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(400);
    gesture.handle({ event: "dictate.up", clean: false });

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: false },
      { kind: "cancel" },
    ]);
  });

  it("a quick press the helper only half saw is abandoned, not latched", () => {
    const { gesture, actions } = pressRecorder();

    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: false });
    vi.advanceTimersByTime(1_000);

    expect(actions).toEqual([{ kind: "prepare" }, { kind: "abandon" }]);
  });

  it("fn+arrow during a hands-free take leaves it running", () => {
    const { gesture, actions } = pressRecorder();
    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: true });

    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.taint" });
    gesture.handle({ event: "dictate.up", clean: false });
    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: true });

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: true },
      { kind: "finish" },
    ]);
  });

  it("after a take ends elsewhere (Esc, a cap), the next press starts a new take", () => {
    const { gesture, actions } = pressRecorder();
    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: true });

    gesture.reset();
    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(180);

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: true },
      { kind: "prepare" },
      { kind: "begin", latched: false },
    ]);
  });
});

describe("the Compose key gesture", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("is Dictate's gesture on the Compose key's events, and hears no other key", () => {
    const actions: GestureAction[] = [];
    const gesture = new KeyGesture("compose", (action) => actions.push(action));

    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "click", x: 10, y: 20 });
    gesture.handle({ event: "compose.down" });
    vi.advanceTimersByTime(180);
    gesture.handle({ event: "dictate.up", clean: true });
    gesture.handle({ event: "compose.up", clean: true });

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: false },
      { kind: "finish" },
    ]);
  });

  it("another key while it is held cancels the press", () => {
    const actions: GestureAction[] = [];
    const gesture = new KeyGesture("compose", (action) => actions.push(action));

    gesture.handle({ event: "compose.down" });
    vi.advanceTimersByTime(200);
    gesture.handle({ event: "compose.taint" });
    gesture.handle({ event: "compose.up", clean: false });

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: false },
      { kind: "cancel" },
    ]);
  });
});

describe("a key set to tap (old Atlas ADR-2153)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a press held however long starts hands-free on release, and the next press finishes it", () => {
    const { gesture, actions } = pressRecorder();
    gesture.mode = "tap";

    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(900);
    gesture.handle({ event: "dictate.up", clean: true });
    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(700);
    gesture.handle({ event: "dictate.up", clean: true });

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "begin", latched: true },
      { kind: "finish" },
    ]);
  });

  it("a spoiled press starts nothing, and changing the mode mid-press drops the press", () => {
    const { gesture, actions } = pressRecorder();
    gesture.mode = "tap";
    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.taint" });
    gesture.handle({ event: "dictate.up", clean: false });
    gesture.handle({ event: "dictate.down" });
    gesture.mode = "hold";
    gesture.handle({ event: "dictate.up", clean: true });

    expect(actions).toEqual([
      { kind: "prepare" },
      { kind: "abandon" },
      { kind: "prepare" },
      { kind: "abandon" },
    ]);
  });
});

it("an input interruption cancels active holds and latches and ignores the stale release", () => {
  vi.useFakeTimers();
  try {
    const { gesture, actions } = pressRecorder();
    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(180);
    gesture.interrupt();
    gesture.handle({ event: "dictate.up", clean: true });
    expect(actions.at(-1)).toEqual({ kind: "cancel" });
    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: true });
    gesture.interrupt();
    expect(actions.filter((action) => action.kind === "cancel")).toHaveLength(2);
    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: true });
    expect(actions.at(-1)).toEqual({ kind: "begin", latched: true });
  } finally {
    vi.useRealTimers();
  }
});
