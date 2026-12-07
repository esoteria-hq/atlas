// A tapped Dictate take, hands-free: when it ends itself for want of speech.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { harness } from "./take-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);

describe("a hands-free Dictate take", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a hands-free take that hears no speech for 4 s cancels itself", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    take.micLive();

    await vi.advanceTimersByTimeAsync(4_000);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("a hands-free take's 4 s without speech count from its start tone, not the key", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    await vi.advanceTimersByTimeAsync(2_000);
    take.micLive();
    expect(take.capsule.cues).toEqual(["start"]);

    await vi.advanceTimersByTimeAsync(3_000);
    take.voice.handlers?.onPartial("Hi Sarah.");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });

  it("a hands-free take whose mic went live late still ends 4 s after its tone without speech", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });
    await vi.advanceTimersByTimeAsync(2_000);
    take.micLive();

    await vi.advanceTimersByTimeAsync(3_999);
    expect(take.voice.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(take.voice.cancelled).toBe(true);
    expect(take.takesEnded()).toBe(1);
  });

  it("a hands-free take that heard speech keeps listening", async () => {
    const take = harness();
    take.controller.handle({ kind: "prepare" });
    await settle();
    take.controller.handle({ kind: "begin", latched: true });

    take.voice.handlers?.onPartial("So about the");
    await vi.advanceTimersByTimeAsync(60_000);

    expect(take.voice.cancelled).toBe(false);
    expect(take.takesEnded()).toBe(0);
  });
});
