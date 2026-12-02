// Screen plus connected data, the part the contract carries today (FIX-SPEC-PILL P20 as amended):
// a Compose run that put up the catalog's Connect card shows its compact form in the capsule, its
// one line and the key `Connect {name}`, which opens Atlas's window on Connectors and closes the
// capsule. Nothing is connected from the capsule, ever. `used` and `seen.pictured` are not in the
// contract, so nothing is drawn for them.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ConnectCard } from "../../src/contract/generated";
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
const connectCard: ConnectCard = {
  id: "connect-1",
  session_id: "compose-1",
  tool_call_id: "t1",
  connector: "amplitude",
  name: "Amplitude",
  why: "Connect Amplitude to read the numbers behind this chart.",
  state: "waiting",
  asked_at: 1_791_558_000,
  category: "answer",
  category_reason: "",
};

describe("the Connect card on a press (P20)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows its line and its key, and the answer takes no Tab", async () => {
    const compose = composeHarness();
    await press(compose, "what are signups this week?");
    compose.engine.send("connect.card", { card: connectCard });
    compose.engine.answer("I can see the chart but not the numbers behind it.");
    const view = compose.capsule.view as Extract<CapsuleView, { kind: "answer" }>;
    expect(view.connect).toEqual({
      name: "Amplitude",
      why: "Connect Amplitude to read the numbers behind this chart.",
    });
    expect(view.insertable).toBe(false);
  });

  it("its key opens Connectors once and the capsule goes", async () => {
    const compose = composeHarness();
    await press(compose, "what are signups this week?");
    compose.engine.send("connect.card", { card: connectCard });
    compose.engine.answer("I can see the chart but not the numbers behind it.");
    compose.controller.connectPressed();
    compose.controller.connectPressed();
    expect(compose.openedConnectors()).toBe(1);
    expect(compose.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
  });

  it("never starts a connection from main/compose", () => {
    const dir = join(__dirname, "../../src/main/compose");
    for (const name of readdirSync(dir))
      expect(readFileSync(join(dir, name), "utf8"), name).not.toMatch(/connection\.start/);
  });
});

describe("the answer's visual, from the engine's field when it comes (P23)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const complete = (extra: object) => ({
    status: "complete",
    text: "Signups rose this week.",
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
    ...extra,
  });

  it("carries a visual inside its bounds, and drops one outside them, the words standing", async () => {
    const compose = composeHarness();
    await press(compose, "how are signups?");
    compose.engine.send(
      "message.complete",
      complete({
        visual: { kind: "figure", label: "Signups this week", value: "1,204" },
        bigger: true,
      }) as never,
    );
    const view = compose.capsule.view as Extract<CapsuleView, { kind: "answer" }>;
    expect(view.visual).toEqual({ kind: "figure", label: "Signups this week", value: "1,204" });
    expect(view.bigger).toBe(true);

    const broken = composeHarness();
    await press(broken, "how are signups?");
    broken.engine.send(
      "message.complete",
      complete({ visual: { kind: "chart", form: "line", label: "x", points: [] } }) as never,
    );
    const words = broken.capsule.view as Extract<CapsuleView, { kind: "answer" }>;
    expect(words.visual).toBeUndefined();
    expect(words.text).toBe("Signups rose this week.");
  });
});
