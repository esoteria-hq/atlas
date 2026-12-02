// Acting back (FIX-SPEC-PILL P21): Tab only where there is somewhere to type. On a Mac an answer is
// insertable only with the capture's `target`, the helper's proof of a field; when the engine says
// an answer is not text to type (`to_type: false`, engine ask 44) it never is. Never silent:
// typing reaches the user's app only through Tab, nothing under main/compose clicks or types in
// the user's app by itself, and a card is decided only by a click or a word on a card the press
// drafted.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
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
const COMPOSE = join(__dirname, "../../src/main/compose");
const sources = () =>
  readdirSync(COMPOSE)
    .filter((name) => name.endsWith(".ts"))
    .map((name) => ({ name, text: readFileSync(join(COMPOSE, name), "utf8") }));

describe("Tab only where there is somewhere to type (P21)", () => {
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

  it("with a field it is", async () => {
    const compose = composeHarness({ platform: "darwin" });
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    expect(answer(compose)?.insertable).toBe(true);
  });

  it("on Windows, which has no target, it is as before", async () => {
    const compose = composeHarness({ platform: "win32" });
    compose.helper.capture = { app: "Outlook" };
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    expect(answer(compose)?.insertable).toBe(true);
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

describe("never silent (P21)", () => {
  it("typing and pasting are reached only through Tab's insert()", () => {
    for (const { name, text } of sources())
      expect(text.match(/\bdeliver\(\{/g)?.length ?? 0, name).toBe(
        name === "controller.ts" ? 1 : 0,
      );
    const controller = readFileSync(join(COMPOSE, "controller.ts"), "utf8");
    const insert = controller.slice(controller.indexOf("protected async insert()"));
    expect(insert.slice(0, insert.indexOf("\n  }\n"))).toContain("deliver({");
    expect(sources().some(({ text }) => /helper\.(insertText|paste)\(/.test(text))).toBe(false);
  });

  it("nothing under main/compose reaches the user's app by itself", () => {
    for (const { name, text } of sources()) expect(text, name).not.toMatch(/mac-apps/);
  });

  it("engine.decide is called only from the drafted card's port", () => {
    const calls = sources().flatMap(({ name, text }) =>
      (text.match(/engine\.decide\(/g) ?? []).map(() => name),
    );
    expect(calls).toEqual(["controller.ts"]);
    const controller = readFileSync(join(COMPOSE, "controller.ts"), "utf8");
    const at = controller.indexOf("engine.decide(");
    expect(controller.slice(controller.lastIndexOf("private draftedCard(", at), at)).toContain(
      "new DraftedCard(",
    );
  });
});
