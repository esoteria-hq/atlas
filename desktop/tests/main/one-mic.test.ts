import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type GestureAction, KeyGesture } from "../../src/main/hotkeys";
import { composeHears, dictateHears } from "../../src/main/one-mic";

/** Dictate's take controller, recording the actions it got. */
function dictateTake() {
  const actions: GestureAction[] = [];
  return {
    actions,
    busy: false,
    handle: (action: GestureAction) => actions.push(action),
    cancel: vi.fn(),
  };
}

/** Compose's controller as the one-mic rules see it. */
function compose(state: { listeningNow?: boolean; active?: boolean } = {}) {
  const actions: GestureAction[] = [];
  return {
    actions,
    listeningNow: state.listeningNow ?? false,
    active: state.active ?? false,
    handle: (action: GestureAction) => actions.push(action),
    cancel: vi.fn(),
  };
}

describe("one microphone for both keys", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a Dictate press while Compose listens is not heard, and the next one is a press of its own", () => {
    const take = dictateTake();
    const listening = compose({ listeningNow: true, active: true });
    const gesture: KeyGesture = new KeyGesture(
      "dictate",
      dictateHears(take, () => gesture, listening),
    );

    gesture.handle({ event: "dictate.down" });
    gesture.handle({ event: "dictate.up", clean: true });
    listening.listeningNow = false;
    listening.active = false;
    gesture.handle({ event: "dictate.down" });
    vi.advanceTimersByTime(180);

    expect(take.actions).toEqual([{ kind: "prepare" }, { kind: "begin", latched: false }]);
    expect(listening.cancel).not.toHaveBeenCalled();
  });

  it("a Dictate press while Compose works or shows an answer closes it first", () => {
    const take = dictateTake();
    const showing = compose({ active: true });
    const gesture: KeyGesture = new KeyGesture(
      "dictate",
      dictateHears(take, () => gesture, showing),
    );

    gesture.handle({ event: "dictate.down" });

    expect(showing.cancel).toHaveBeenCalledOnce();
    expect(take.actions).toEqual([{ kind: "prepare" }]);
  });

  it("a Compose press takes the microphone from a Dictate take", () => {
    const take = { ...dictateTake(), busy: true };
    const controller = compose();
    const hear = composeHears(controller, take);

    hear({ kind: "prepare" });
    hear({ kind: "begin", latched: false });

    expect(take.cancel).toHaveBeenCalledOnce();
    expect(controller.actions).toEqual([{ kind: "prepare" }, { kind: "begin", latched: false }]);
  });
});
