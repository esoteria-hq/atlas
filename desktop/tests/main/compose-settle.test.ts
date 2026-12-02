// The answer stays while the user works (FIX-SPEC-PILL P22 as FIX-SPEC-PILL-2 changes it, P-R206):
// a click outside the sheet and the bar never closes an answer. Once per answer it settles: Esc
// and Tab go back to the app, the view is sent again settled with no Tab hint, and its clock is at
// least SETTLED_MS. A waiting card settles the same way, its keys still there, its 60 s unchanged.
// ✕ closes; Esc before any click still closes fast.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SETTLED_MS } from "../../src/main/compose/capsule-words";
import type { CapsuleView } from "../../src/preload/bridge";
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
const view = (compose: Harness) =>
  compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined;
/** A point well outside the fake capsule's box. */
const outside = { x: 20, y: 20 };

describe("a click outside settles the answer, never closes it (P22, P-R206)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("keeps the answer, gives Esc and Tab back, and sends it again settled", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    expect(compose.tab.armed).toBe(true);
    compose.controller.click(outside.x, outside.y);

    expect(view(compose)).toMatchObject({ kind: "answer", settled: true, insertable: false });
    expect(compose.escape.armed).toBe(false);
    expect(compose.tab.armed).toBe(false);
    expect(compose.capsule.views.some((v) => v.kind === "hidden")).toBe(false);
  });

  it("a second click outside changes nothing", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    compose.controller.click(outside.x, outside.y);
    const shown = compose.capsule.views.length;
    compose.controller.click(outside.x, outside.y);
    expect(compose.capsule.views.length).toBe(shown);
  });

  it("stands at least SETTLED_MS once settled", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    await vi.advanceTimersByTimeAsync(7_000);
    compose.controller.click(outside.x, outside.y);
    await vi.advanceTimersByTimeAsync(SETTLED_MS - 100);
    expect(compose.capsule.view?.kind).toBe("answer");
    await vi.advanceTimersByTimeAsync(200);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("never closes fast on a click; Esc before any click does", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    compose.controller.click(outside.x, outside.y);
    expect(compose.capsule.views).not.toContainEqual({ kind: "hidden", closing: "fast" });
    const other = composeHarness();
    await press(other, "what is she asking?");
    other.engine.answer("Whether Thursday works.");
    other.escape.press();
    expect(other.capsule.view).toEqual({ kind: "hidden", closing: "fast" });
  });

  it("✕ closes a settled answer", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    compose.controller.click(outside.x, outside.y);
    compose.controller.closePressed();
    expect(compose.capsule.view?.kind).toBe("hidden");
  });

  it("a click on the capsule itself settles nothing", async () => {
    const compose = composeHarness();
    await press(compose, "what is she asking?");
    compose.engine.answer("Whether Thursday works.");
    const { x, y } = compose.capsule.bounds;
    compose.controller.click(x + 10, y + 10);
    expect(view(compose)?.settled).toBeUndefined();
    expect(compose.escape.armed).toBe(true);
  });

  it("a waiting card settles the same way: its keys stay, its 60 s unchanged", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya for Thursday");
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting for your approval.");
    await vi.advanceTimersByTimeAsync(10_000);
    compose.controller.click(outside.x, outside.y);
    expect(view(compose)).toMatchObject({ settled: true, card: { waiting: true } });
    await vi.advanceTimersByTimeAsync(49_900);
    expect(compose.capsule.view?.kind).toBe("answer");
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(compose.engine.decisions).toHaveLength(1);
  });

  it("over another app the next press follows a settled answer up", async () => {
    const compose = composeHarness();
    await press(compose, "reply saying Thursday works");
    compose.engine.answer("Thursday works for me.");
    compose.controller.click(outside.x, outside.y);
    await press(compose, "shorter");
    expect(compose.engine.presses.map((p) => p.instruction)).toEqual([
      "reply saying Thursday works",
      "shorter",
    ]);
  });
});

describe("taught three times: hold the key to ask more (P22)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("an answer with no card and no Tab hint carries askMore while fewer than three were taught", async () => {
    const compose = composeHarness({ teach: true });
    await press(compose, "what did you change?");
    // An answer after an action is words to read: no Tab hint.
    compose.engine.answer("I moved the call to Thursday.", "complete", { acted: true });
    expect(view(compose)).toMatchObject({ askMore: true, insertable: false });
  });

  it("never with a Tab hint or a card", async () => {
    const tab = composeHarness({ teach: true });
    await press(tab, "reply saying Thursday works");
    tab.engine.answer("Thursday works for me.");
    expect(view(tab)?.askMore).toBeUndefined();
    const card = composeHarness({ teach: true });
    await press(card, "invite Priya");
    card.engine.send("approval.request", { card: draftedCard() });
    card.engine.answer("It's waiting.");
    expect(view(card)?.askMore).toBeUndefined();
  });
});

describe("a follow-up looks again (P22)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it.each(["private_window", "unchecked_browser", "blocked_app"])(
    "a %s refusal replaces the previous public context and cannot read a lazy highlight",
    async (noImage) => {
      const compose = composeHarness();
      compose.helper.capture.selection = "V12_OLD_PUBLIC_SELECTION";
      await press(compose, "what is this?");
      compose.engine.answer("The public page.");
      compose.helper.capture = {
        app: "Safari",
        noImage,
        title: "V12_PRIVATE_TITLE",
        selectionTarget: "V12_PRIVATE_TARGET",
        target: "V12_INSERT_TARGET",
        image: { media_type: "image/jpeg", data: "/9j/V12_PRIVATE_PICTURE" },
      };
      const read = vi.spyOn(compose.helper, "captureSelection");
      await press(compose, "and this window?");
      expect(compose.engine.presses[1]?.screen).toEqual({
        app: "Safari",
        title: null,
        url: null,
        selection: null,
        image: null,
        unseen: noImage === "blocked_app" ? "never_look" : "private",
      });
      expect(read).not.toHaveBeenCalled();
    },
  );

  it("captures for the follow-up and sends the new picture", async () => {
    const compose = composeHarness();
    await press(compose, "what is this chart?");
    compose.engine.answer("Signups by week.");
    compose.helper.capture = {
      app: "Google Chrome",
      target: "t2",
      image: { media_type: "image/jpeg", data: "/9j/second" },
    };
    await press(compose, "and this one?");
    expect(compose.helper.captures).toBe(2);
    expect(compose.engine.presses[1]?.screen.image?.data).toBe("/9j/second");
  });

  it("over a waiting card, words not for the card send the new picture as a follow-up", async () => {
    const compose = composeHarness();
    await press(compose, "invite Priya");
    compose.engine.send("approval.request", { card: draftedCard() });
    compose.engine.answer("It's waiting.");
    compose.helper.capture = {
      app: "Slack",
      target: "t2",
      image: { media_type: "image/jpeg", data: "/9j/second" },
    };
    await press(compose, "summarize this thread");
    expect(compose.helper.captures).toBe(2);
    expect(compose.engine.presses[1]?.screen.image?.data).toBe("/9j/second");
    const pressed = compose.beats.filter(([kind]) => kind === "compose.pressed");
    expect(pressed[1]?.[2]).toMatch(/ follow=1 app=Slack$/);
  });

  it("keeps the first press's context when the new capture saw nothing", async () => {
    const compose = composeHarness();
    compose.helper.capture.selection = "The original message.";
    await press(compose, "Draft a reply");
    compose.engine.answer("Version one.");
    compose.helper.capture = {};
    await press(compose, "warmer");
    expect(compose.engine.presses[1]?.screen.selection).toBe("The original message.");
    expect(compose.engine.presses[1]?.screen.image?.data).toBe("/9j/picture");
  });

  it("an answer to questions does not capture again", async () => {
    const compose = composeHarness();
    await press(compose, "reply to Priya");
    compose.engine.send("questions.asked", {
      tool_call_id: "ask-1",
      questions: [{ question: "Which day?", options: ["Monday"], answer_kind: "choice" }],
    } as never);
    compose.engine.answer("One thing first.");
    await press(compose, "Monday");
    expect(compose.helper.captures).toBe(1);
  });
});
