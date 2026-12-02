// The two tells (FIX-SPEC-PILL P12): inside Atlas the lit card's light answers the key for as long
// as it is down (the window is told down, then up); over another app it never is, and the ring is
// two hairlines with no glow and no cyan.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FADE_MS, HOLD_MS, RING_PAGE } from "../../src/main/compose/capture-ring";
import { composeHarness } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("the key, told to Atlas's window", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("is down from the press in Atlas to its release, and up after", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.voice.final = async () => "send it";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    const whileDown = [...compose.atlasWindow.pressings];
    compose.controller.handle({ kind: "finish" });
    await settle();
    expect(whileDown).toEqual([true]);
    expect(compose.atlasWindow.pressings).toEqual([true, false]);
  });

  it("is up again when a press over Atlas is spoiled before it began", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "abandon" });
    expect(compose.atlasWindow.pressings).toEqual([true, false]);
  });

  it("is never told of a press over another app", async () => {
    const compose = composeHarness();
    compose.voice.final = async () => "reply yes";
    compose.controller.handle({ kind: "prepare" });
    await settle();
    compose.controller.handle({ kind: "begin", latched: false });
    compose.controller.handle({ kind: "finish" });
    await settle();
    expect(compose.atlasWindow.pressings).toEqual([]);
  });
});

describe("the capture ring", () => {
  it("is two hairlines, void and chalk, with no glow and no cyan", () => {
    expect(RING_PAGE).not.toMatch(/7df9ff/i);
    for (const shadow of RING_PAGE.match(/box-shadow:[^;}]+/g) ?? [])
      for (const layer of shadow.replace("box-shadow:", "").split(/,(?![^(]*\))/)) {
        const lengths = layer.match(/-?[\d.]+px|\b0\b/g) ?? [];
        // offset-x offset-y blur: a blur radius above zero is a glow.
        expect(parseFloat(lengths[2] ?? "0"), layer).toBe(0);
      }
    expect(RING_PAGE).toContain("border:1px solid rgba(9,9,13,.7)");
    expect(RING_PAGE).toContain("inset 0 0 0 1px #edebf0");
    expect([HOLD_MS, FADE_MS]).toEqual([500, 300]);
  });
});
