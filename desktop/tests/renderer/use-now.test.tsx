// One clock for every label that says a time relative to now: a window redraws them together on
// the whole minute and when the computer wakes.
import { act, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clockOf } from "../../src/renderer/lib/time";
import { useMinute } from "../../src/renderer/lib/use-now";
import { wait } from "./open-session";

let draws: string[] = [];

function Label({ name }: { name: string }) {
  const now = useMinute();
  draws.push(name);
  return <p aria-label={name}>{clockOf(now)}</p>;
}

function Page() {
  const [second, setSecond] = useState(false);
  return (
    <>
      <Label name="first" />
      {second ? <Label name="second" /> : null}
      <button type="button" onClick={() => setSecond(true)}>
        Show the second
      </button>
    </>
  );
}

let wake: () => void = () => undefined;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2026, 9, 14, 9, 30, 10));
  draws = [];
  Object.assign(window, {
    atlas: {
      power: {
        onWake: (heard: () => void) => {
          wake = heard;
          return () => {
            wake = () => undefined;
          };
        },
      },
    },
  });
});

afterEach(() => {
  vi.useRealTimers();
});

const said = (name: string) => screen.getByRole("paragraph", { name }).textContent;

describe("the clock every label reads", () => {
  it("redraws two labels mounted 30 seconds apart together, once on each whole minute", async () => {
    render(<Page />);
    await wait(30_000);
    act(() => screen.getByRole("button", { name: "Show the second" }).click());
    expect([said("first"), said("second")]).toEqual(["9:30 am", "9:30 am"]);
    draws = [];

    await wait(20_000);
    expect([said("first"), said("second")]).toEqual(["9:31 am", "9:31 am"]);
    expect(draws.sort()).toEqual(["first", "second"]);

    await wait(59_000);
    expect(draws.sort()).toEqual(["first", "second"]);
    await wait(1_000);
    expect([said("first"), said("second")]).toEqual(["9:32 am", "9:32 am"]);
    expect(draws.sort()).toEqual(["first", "first", "second", "second"]);
  });

  it("reads the clock again when the computer wakes, though no timer ran while it slept", async () => {
    render(<Page />);
    expect(said("first")).toBe("9:30 am");

    vi.setSystemTime(new Date(2026, 9, 14, 11, 5, 20));
    act(() => wake());

    expect(said("first")).toBe("11:05 am");
  });
});
