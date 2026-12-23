// Acting back: Tab only where there is somewhere to type.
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

  it("with a field it is", async () => {
    const compose = composeHarness({ platform: "darwin" });
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    expect(answer(compose)?.insertable).toBe(true);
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

describe("never silent", () => {
  it("typing and pasting are reached only through Tab's insert()", () => {
    const calls = (pattern: RegExp) =>
      sources().flatMap(({ name, text }) => (text.match(pattern) ?? []).map(() => name));
    expect(calls(/\bdeliver\(\{/g)).toEqual(["insert-draft.ts"]);
    expect(calls(/\bwriting\.draft\(/g)).toEqual(["insert-draft.ts"]);
    expect(calls(/\bawait insertDraft\(/g)).toEqual(["controller.ts"]);
    const controller = readFileSync(join(COMPOSE, "controller.ts"), "utf8");
    const insert = controller.slice(controller.indexOf("protected async insert()"));
    expect(insert.slice(0, insert.indexOf("\n  }\n"))).toContain("await insertDraft(");
    expect(calls(/helper\.(insertText|writeText|paste|undoWriting)\(/g)).toEqual([]);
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
