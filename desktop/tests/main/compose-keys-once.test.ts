// A key the capsule takes from other apps acts once (FIX-SPEC-PILL-2 P-R200). The system hands Tab
// and Esc to main, not to the capsule's page, so the page's fresh-press guard never sees them:
// Tab disarms itself before it awaits anything, and an answer it could not put in comes back with
// no Tab. Esc only ever cancels, stops or closes, so a repeat can close one more layer and never
// send. The capsule's page has no key handler of its own beyond the guard.
import { readdirSync, readFileSync, statSync } from "node:fs";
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

describe("Tab acts once per answer (P-R200)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("held down, 21 calls in one tick type the answer once, with one beat", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    for (let i = 0; i < 21; i += 1) compose.tab.press();
    await settle();
    for (let i = 0; i < 21; i += 1) compose.tab.press();
    await settle();

    expect(compose.helper.inserted).toEqual(["Thursday works for me."]);
    expect(compose.beats.filter(([kind]) => kind === "compose.typed")).toHaveLength(1);
  });

  it("disarms Tab before it awaits anything", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    compose.tab.press();
    expect(compose.tab.armed).toBe(false);
  });

  it("an answer it could not put in comes back with its line and Copy, and no Tab", async () => {
    const compose = composeHarness();
    compose.helper.insertResult = "not_insertable";
    compose.clipboard.writeText = async () => {
      throw new Error("write refused");
    };
    await press(compose, "Write a reply");
    compose.engine.answer("Keep this draft.");
    compose.tab.press();
    await settle();

    expect(answer(compose)).toMatchObject({
      kind: "answer",
      text: "Keep this draft.",
      insertable: false,
    });
    expect(compose.tab.armed).toBe(false);
    // A press the system repeats tries nothing again: the one attempt was the first.
    compose.tab.press();
    await settle();
    expect(compose.helper.inserted).toEqual(["Keep this draft."]);
  });
});

describe("Esc only ever cancels, stops or closes (P-R200, P-R201)", () => {
  it("escapePressed calls nothing that sends, decides, types or asks the engine", () => {
    const source = readFileSync(join(__dirname, "../../src/main/compose/controller.ts"), "utf8");
    const body = source.slice(source.indexOf("protected escapePressed(): void {"));
    const end = body.indexOf("\n  }\n");
    const handler = body.slice(0, end);
    const calls = [...handler.matchAll(/this\.(?:[\w.?]+\.)?(\w+)\(/g)].map((m) => m[1]);
    // dropReview drops the words a press holds for review, unsent: a cancel.
    expect(new Set(calls)).toEqual(
      new Set(["listeningEscape", "stop", "dropConfirm", "dropReview", "close"]),
    );
  });
});

describe("the capsule's page has no key handler of its own (P-R200)", () => {
  const files = (dir: string): string[] =>
    readdirSync(dir).flatMap((name) => {
      const path = join(dir, name);
      return statSync(path).isDirectory() ? files(path) : [path];
    });

  it("no onKeyDown, onKeyUp or key listener under renderer/app/capsule", () => {
    const found = files(join(__dirname, "../../src/renderer/app/capsule"))
      .filter((path) => /\.(tsx?|jsx?)$/.test(path))
      .flatMap((path) =>
        readFileSync(path, "utf8")
          .split("\n")
          .filter((line) => /onKey(Down|Up)|addEventListener\(\s*["']key/.test(line))
          .map((line) => `${path}: ${line.trim()}`),
      );
    expect(found).toEqual([]);
  });
});
