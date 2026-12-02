// "What needs me?" said with the Compose key over any app (ESO-101): the capsule says how many
// things need the user, and puts the first in front of them: an approval card to decide there, by a
// click or by voice with Undo, or the first thing named for Needs you. Never sent as a request.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { asksWhatNeedsMe } from "../../src/main/compose/controller";
import { composeHarness, draftedCard } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

async function say(compose: Harness, words: string): Promise<void> {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

const answer = (compose: Harness) =>
  compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined;

describe("what needs me, over any app", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("hears the ways of asking, and nothing else", () => {
    for (const words of ["What needs me?", "what's waiting for me", "Atlas, what needs me please"])
      expect(asksWhatNeedsMe(words)).toBe(true);
    for (const words of ["what needs me to call Priya", "draft what needs doing"])
      expect(asksWhatNeedsMe(words)).toBe(false);
  });

  it("puts the first card in front of the user, decided there at once, never sent as a request", async () => {
    const compose = composeHarness();
    const card = draftedCard();
    compose.engine.standing.set(card.id, card);
    compose.setNeeds({
      ringing: [],
      quiet: [],
      count: 3,
      now: 2,
      items: [
        {
          key: `card:${card.id}`,
          kind: "yes",
          now: true,
          title: card.summary,
          cardId: card.id,
          contentRevision: 1,
          yesWord: card.yes_word,
          open: { card: card.id },
        },
      ],
    });

    await say(compose, "What needs me?");

    expect(compose.engine.presses).toEqual([]);
    expect(answer(compose)).toMatchObject({
      line: "3 things need you, 2 now.",
      card: { id: card.id, summary: card.summary, waiting: true },
    });
    compose.controller.decidePressed(card.id, "approve");
    await settle();
    expect(compose.engine.decisions).toEqual([
      { card: card.id, decision: "approve", by: "pressed" },
    ]);
  });

  it("names the first thing when it isn't a card, and says when nothing needs the user", async () => {
    const compose = composeHarness();
    compose.setNeeds({
      ringing: [],
      quiet: [],
      count: 1,
      now: 1,
      items: [
        {
          key: "work:w",
          kind: "answer",
          now: true,
          title: "Which contract should the Litware renewal follow?",
          cardId: null,
          contentRevision: null,
          yesWord: null,
          open: {
            target: {
              session_id: "job-w",
              meeting_id: null,
              execution_id: "w",
              document_id: null,
              person_id: null,
              card_id: null,
            },
          },
        },
      ],
    });
    await say(compose, "what needs me");
    expect(answer(compose)).toMatchObject({
      line: "One thing needs you, now.",
      text: "First: Which contract should the Litware renewal follow? It's waiting in Needs you.",
    });

    const empty = composeHarness();
    await say(empty, "what needs me");
    expect(answer(empty)).toMatchObject({ line: "Nothing needs you right now." });
    expect(empty.engine.presses).toEqual([]);
  });

  it("cancels a pending card lookup without letting its late answer replace another press", async () => {
    const compose = composeHarness();
    let resolveCard: (card: ReturnType<typeof draftedCard>) => void = () => undefined;
    compose.engine.card = () =>
      new Promise((resolve) => {
        resolveCard = resolve;
      });
    const card = draftedCard();
    compose.setNeeds({
      ringing: [],
      quiet: [],
      count: 1,
      now: 1,
      items: [
        {
          key: `card:${card.id}`,
          kind: "yes",
          now: true,
          title: card.summary,
          cardId: card.id,
          contentRevision: 1,
          yesWord: "Send",
          open: { card: card.id },
        },
      ],
    });
    await say(compose, "what needs me");
    expect(compose.controller.active).toBe(true);
    expect(compose.escape.armed).toBe(true);
    compose.escape.press();
    await say(compose, "Draft a new email");
    const current = compose.capsule.view;
    resolveCard(card);
    await settle();
    expect(compose.capsule.view).toBe(current);
    expect(compose.engine.presses).toHaveLength(1);
  });

  it("reports a failed lookup and lets the next press proceed", async () => {
    const compose = composeHarness();
    const card = draftedCard();
    compose.engine.card = async () => {
      throw new Error("connection lost");
    };
    compose.setNeeds({
      ringing: [],
      quiet: [],
      count: 1,
      now: 1,
      items: [
        {
          key: `card:${card.id}`,
          kind: "yes",
          now: true,
          title: card.summary,
          cardId: card.id,
          contentRevision: 1,
          yesWord: "Send",
          open: { card: card.id },
        },
      ],
    });
    await say(compose, "what needs me");
    expect(compose.capsule.view).toMatchObject({ kind: "notice" });
    expect(compose.controller.active).toBe(false);
    await say(compose, "Draft an email");
    expect(compose.engine.presses).toHaveLength(1);
  });
});
