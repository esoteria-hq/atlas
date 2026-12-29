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
const answer = (compose: Harness) =>
  compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined;

describe("Tab only where there is somewhere to type", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("on a Mac, a text answer with no field is not insertable, and Tab stays the app's", async () => {
    const compose = composeHarness({ platform: "darwin" });
    compose.helper.capture = { app: "Google Chrome" };
    await press(compose, "what is this chart?");
    compose.engine.answer("Signups by week.");
    expect(answer(compose)?.insertable).toBe(false);
    expect(compose.tab.armed).toBe(false);
  });
  it("on Windows, a text answer with no target is not insertable, and with a target it is", async () => {
    const withoutTarget = composeHarness({ platform: "win32" });
    withoutTarget.helper.capture = { app: "Outlook" };
    await press(withoutTarget, "what is this email about?");
    withoutTarget.engine.answer("Budget sign-off.");
    expect(answer(withoutTarget)?.insertable).toBe(false);
    expect(withoutTarget.tab.armed).toBe(false);

    const withTarget = composeHarness({ platform: "win32" });
    withTarget.helper.capture = { app: "Outlook", targets: { insert: "win-target" } };
    await press(withTarget, "reply saying Thursday works");
    withTarget.engine.answer("Thursday works for me.");
    expect(answer(withTarget)?.insertable).toBe(true);
  });

  it("an answer the engine says is not to type (to_type false) never takes Tab", async () => {
    const compose = composeHarness({ platform: "darwin" });
    await press(compose, "what is she asking?");
    compose.engine.send("message.complete", {
      status: "complete",
      text: "Whether Thursday works.",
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
      to_type: false,
    } as never);
    expect(answer(compose)?.insertable).toBe(false);
  });
});

describe("never silent", () => {});
