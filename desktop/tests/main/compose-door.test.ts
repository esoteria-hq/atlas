// The door is the 2026-10-20 door (FIX-SPEC-PILL P47): when the engine says a press's answer can be
// opened in Atlas (`openable`, pill ask 3), the sheet has one door, and ⌘J is taken from the app in
// front only while an unsettled sheet with a door shows. A click and the key do the same, once:
// Atlas's window comes forward on the press's session and the capsule goes, fast.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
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
const complete = (openable: boolean) =>
  ({
    status: "complete",
    text: "Signups rose 12% this week.",
    acted: false,
    checked_in: false,
    error: null,
    usage: {
      input_tokens: 0,
      cached_tokens: 0,
      cache_write_tokens: 0,
      output_tokens: 0,
      reasoning_tokens: 0,
      cost_usd: 0,
    },
    ...(openable && { openable: true }),
  }) as never;
const answer = (compose: Harness) =>
  compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined;

describe("the door (P47)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("without openable there is no door and no ⌘J", async () => {
    const compose = composeHarness();
    await press(compose, "how are signups?");
    compose.engine.send("message.complete", complete(false));
    expect(answer(compose)?.openable).toBeUndefined();
    expect(compose.door.armed).toBe(false);
  });

  it("with it, ⌘J is held while the sheet is unsettled, and given back when it settles", async () => {
    const compose = composeHarness();
    await press(compose, "how are signups?");
    compose.engine.send("message.complete", complete(true));
    expect(answer(compose)?.openable).toBe(true);
    expect(compose.door.armed).toBe(true);
    compose.controller.click(20, 20);
    expect(compose.door.armed).toBe(false);
  });

  it("the key and a click do the same, once: the window on the press's session, the capsule gone", async () => {
    const compose = composeHarness();
    await press(compose, "how are signups?");
    compose.engine.send("message.complete", complete(true));
    compose.door.press();
    compose.controller.doorPressed();
    expect(compose.sessionsOpened).toEqual(["compose-1"]);
    expect(compose.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
    expect(compose.door.armed).toBe(false);
  });

  it("is given back at the next press", async () => {
    const compose = composeHarness();
    await press(compose, "how are signups?");
    compose.engine.send("message.complete", complete(true));
    compose.controller.handle({ kind: "prepare" });
    await settle();
    expect(compose.door.armed).toBe(false);
  });
});
