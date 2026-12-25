// The two tells of a held key: the lit card's light inside Atlas, the ring over another app.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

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

describe("the capture ring", () => {});
