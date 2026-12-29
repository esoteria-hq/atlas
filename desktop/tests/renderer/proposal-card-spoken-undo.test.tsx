// Regression tests for useSpokenAfterUndo stability across re-renders and unmounts.
import { useStore } from "@nanostores/react";
import { act, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useSpokenAfterUndo } from "../../src/renderer/components/proposal-card";
import { $heard, type Heard, undoHeard } from "../../src/renderer/store/voice";

describe("useSpokenAfterUndo", () => {
  afterEach(() => {
    for (const id of Object.keys($heard.get())) undoHeard(id);
    vi.useRealTimers();
  });

  it("keeps a spoken value alive when the card re-renders with a fresh callback", () => {
    vi.useFakeTimers();
    const heard: Heard = {
      target: "card-value",
      verb: "value",
      words: "fifty thousand",
      at: Date.now(),
    };
    $heard.set({ [heard.target]: heard });
    const ran = vi.fn();

    function Host({ version }: { version: number }) {
      const current = useStore($heard)[heard.target] ?? null;
      useSpokenAfterUndo(current, (verb, by, item) => ran(verb, by, item, version));
      return <div>{version}</div>;
    }

    const { rerender } = render(<Host version={1} />);
    rerender(<Host version={2} />);
    act(() => vi.advanceTimersByTime(6_000));

    expect(ran).toHaveBeenCalledTimes(1);
    expect(ran).toHaveBeenCalledWith("value", "spoken", heard, 2);
  });

  it("does not churn timers on re-render and uses the latest offScreen callback on unmount", () => {
    vi.useFakeTimers();
    const heard: Heard = { target: "card-send", verb: "approve", words: "send it", at: Date.now() };
    $heard.set({ [heard.target]: heard });
    const ran = vi.fn();
    const left = vi.fn();
    const timeouts = vi.spyOn(globalThis, "setTimeout");

    function Host({ version }: { version: number }) {
      useSpokenAfterUndo(
        heard,
        (verb) => ran(verb, version),
        (item) => left(item.verb, version),
      );
      return <div>{version}</div>;
    }

    const { rerender, unmount } = render(<Host version={1} />);
    const afterMount = timeouts.mock.calls.length;
    rerender(<Host version={2} />);
    rerender(<Host version={3} />);
    expect(timeouts.mock.calls.length).toBe(afterMount);

    unmount();
    act(() => vi.advanceTimersByTime(6_000));
    expect(ran).not.toHaveBeenCalled();
    expect(left).toHaveBeenCalledTimes(1);
    expect(left).toHaveBeenCalledWith("approve", 3);
    timeouts.mockRestore();
  });
});
