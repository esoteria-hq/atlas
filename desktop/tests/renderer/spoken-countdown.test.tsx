// The undo's countdown on a heard card: it says the whole seconds left, and draws once per second,
// on the moment the shown number changes, never four times a second.
import { act, render, screen } from "@testing-library/react";
import { Profiler } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SpokenBar } from "../../src/renderer/components/proposal-card";

describe("the undo countdown", () => {
  afterEach(() => vi.useRealTimers());

  it("counts the whole seconds down, one draw for each second", () => {
    vi.useFakeTimers();
    const at = Date.now();
    let draws = 0;
    render(
      <Profiler id="bar" onRender={() => draws++}>
        <SpokenBar
          heard={{ target: "card", verb: "approve", words: "send it", at }}
          doing="Sending"
        />
      </Profiler>,
    );
    const shown = () => screen.getByRole("status").textContent;
    // A quarter second at a time, as the old 250 ms tick drew it.
    const seen: string[] = [];
    for (let ms = 0; ms < 6_000; ms += 250) {
      const words = shown() ?? "";
      const left = /in (\d) s/.exec(words)?.[1] ?? "";
      if (seen.at(-1) !== left) seen.push(left);
      act(() => vi.advanceTimersByTime(250));
      // Each number changes on its whole second, as before.
      if (ms + 250 === 750) expect(shown()).toContain("Sending in 5 s");
      if (ms + 250 === 1_000) expect(shown()).toContain("Sending in 4 s");
      if (ms + 250 === 4_750) expect(shown()).toContain("Sending in 1 s");
      if (ms + 250 === 5_000) expect(shown()).toContain("Sending in 0 s");
    }
    expect(shown()).toContain("Heard “send it”. Sending in 0 s");
    expect(seen).toEqual(["5", "4", "3", "2", "1", "0"]);
    // The first draw and one per second after it: 4, 3, 2, 1, 0.
    expect(draws).toBe(6);
  });
});
