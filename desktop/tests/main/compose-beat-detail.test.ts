// Counting presses on the channel that exists (FIX-SPEC-PILL P26): `compose.pressed` and
// `compose.answered` carry a pinned grammar of details, and a press handled in Atlas's window
// leaves one beat. Never a word the user said, a title, an address or its host, a highlight or an
// answer: only the app's name.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { answeredDetail, pressedDetail } from "../../src/main/compose/beat-detail";
import { composeHarness, draftedCard } from "./compose-harness";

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

describe("the beats' details (P26)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("follow the pinned grammars", () => {
    expect(
      pressedDetail({ where: "app", look: "picture", follow: false, app: "Google Chrome" }),
    ).toBe("where=app look=picture follow=0 app=Google Chrome");
    expect(
      pressedDetail({ where: "app", look: "unchecked_browser", follow: true, app: "x".repeat(60) }),
    ).toMatch(/^where=app look=unchecked_browser follow=1 app=x{40}$/);
    expect(answeredDetail({ status: "complete", shown: "card", ms: 1234.6 })).toBe(
      "complete shown=card ms=1235",
    );
    expect(pressedDetail({ where: "app", look: "none", follow: false, app: null })).toMatch(
      /^where=app look=none follow=0 app=-?$/,
    );
  });

  it("carry no word, title, address, host, highlight or answer", async () => {
    const compose = composeHarness();
    compose.helper.capture = {
      app: "Google Chrome",
      title: "ZZTITLE",
      url: "https://zzhost.example/zzpath",
      selection: "ZZSELECTION",
      target: "t",
      image: { media_type: "image/jpeg", data: "/9j/p" },
    };
    await press(compose, "ZZWORDS please");
    compose.engine.answer("ZZANSWER text");
    const beats = JSON.stringify(compose.beats);
    expect(beats).not.toMatch(/ZZ|zzhost/);
    const pressed = compose.beats.find(([kind]) => kind === "compose.pressed");
    expect(pressed?.[2]).toBe("where=app look=picture follow=0 app=Google Chrome");
    const answered = compose.beats.find(([kind]) => kind === "compose.answered");
    expect(answered?.[2]).toMatch(/^complete shown=answer ms=\d+$/);
  });

  it("count a card kept for Needs you, with Atlas's window in front, as the answer shown", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya");
    compose.atlasInFront(true);
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting.");
    expect(compose.capsule.view).toMatchObject({ kind: "answer" });
    expect(compose.capsule.view).not.toHaveProperty("card");
    const answered = compose.beats.find(([kind]) => kind === "compose.answered");
    expect(answered?.[2]).toMatch(/^complete shown=answer ms=\d+$/);
  });

  it("time an ask with no key let go from the ask itself, never an earlier release", async () => {
    const compose = composeHarness();
    await press(compose, "reply to Priya");
    compose.engine.send("questions.asked", {
      tool_call_id: "ask-1",
      questions: [{ question: "Which day?", options: ["Monday"], answer_kind: "choice" }],
    } as never);
    compose.engine.answer("One thing first.");
    await vi.advanceTimersByTimeAsync(90_000);
    compose.controller.answered(["Monday"]);
    await settle();
    compose.engine.answer("Sent.");
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    compose.atlasWindow.takes = false;
    void compose.controller.said("what's next?");
    await settle();
    compose.engine.answer("Nothing.");
    const answered = compose.beats.filter(([kind]) => kind === "compose.answered");
    expect(answered.map(([, , detail]) => detail?.replace(/^.* ms=/, ""))).toEqual([
      expect.any(String),
      "0",
      "0",
    ]);
  });

  it("a press handled in Atlas's window sends exactly one beat", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = {
      kind: "acted",
      notice: "Opening Sales.",
      short: "Opening Sales.",
    };
    await press(compose, "open Sales");
    expect(compose.beats).toEqual([["compose.pressed", null, "where=atlas outcome=acted"]]);
  });

  // FIX-SPEC-QUEUE Q-R7 (batch 3): a first spoken yes the window asks about first leaves the
  // capsule at once, quiet, and its one beat says outcome=asked.
  it("a press the window asks about first: the capsule goes quietly, outcome=asked", async () => {
    const compose = composeHarness();
    compose.atlasInFront(true);
    compose.atlasWindow.answer = { kind: "asked" };
    await press(compose, "send it");
    expect(compose.beats).toEqual([["compose.pressed", null, "where=atlas outcome=asked"]]);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
    expect(compose.capsule.cues).toEqual([]);
  });
});
