// A drafted card's confirm in the capsule: the engine's spoken confirm asked about first (N6),
// a confirm pending when the card changes, and the send key following the card's recipient (F3).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { draftedCard } from "./compose-harness";
import { settle, say, drafted, shownCard } from "./compose-card-press";

// N6's confirm screen stays for a card the press drafted (RN4, merge B2): with the engine's spoken
// confirm on it, a spoken yes is asked about first, and only "yes" sends.
describe("a drafted card carrying the engine's spoken confirm", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("asks first, drops back on another word or the clock, and sends on yes", async () => {
    const compose = await drafted([
      {
        ...draftedCard(),
        spoken_confirm: { question: "Send it to Priya?", wait_ms: 30_000 },
      } as ReturnType<typeof draftedCard>,
    ]);
    const approve = () =>
      (compose.engine.reading = {
        verb: "approve",
        phrase_ids: [],
        words: null,
        amount: null,
        currency: null,
        book: null,
      });
    approve();
    await say(compose, "send it");
    expect(compose.engine.decisions).toEqual([]);
    expect(shownCard(compose)?.confirm).toMatchObject({ question: "Send it to Priya?" });

    await vi.advanceTimersByTimeAsync(30_000);
    expect(shownCard(compose)?.confirm).toBeUndefined();
    expect(compose.engine.decisions).toEqual([]);

    approve();
    await say(compose, "send it");
    approve();
    await say(compose, "yes");
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "spoken" },
    ]);
  });
});

// F2 (SAFETY-READ-B1, steward checkpoint 33): a card that changes while its spoken yes is being
// confirmed drops the question and its clock; a "yes" then sends nothing.
describe("a confirm pending when the card changes", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a rewording during the confirm drops it; the next yes sends nothing", async () => {
    const confirmable = {
      ...draftedCard(),
      spoken_confirm: { question: "Send it to Priya?", wait_ms: 30_000 },
    } as ReturnType<typeof draftedCard>;
    const compose = await drafted([confirmable]);
    const approve = () =>
      (compose.engine.reading = {
        verb: "approve",
        phrase_ids: [],
        words: null,
        amount: null,
        currency: null,
        book: null,
      });
    approve();
    await say(compose, "send it");
    expect(shownCard(compose)?.confirm).toMatchObject({ question: "Send it to Priya?" });

    compose.engine.send("approval.update", {
      card: {
        ...confirmable,
        summary: "Invite priya@acme.com: Friday 10am",
        content_revision: 2,
      } as ReturnType<typeof draftedCard>,
    });
    await settle();
    expect(shownCard(compose)?.confirm).toBeUndefined();

    approve();
    await say(compose, "yes");
    expect(compose.engine.decisions).toEqual([]);
  });

  it("an update that changes nothing the user heard keeps it; the next yes sends", async () => {
    const confirmable = {
      ...draftedCard(),
      spoken_confirm: { question: "Send it to Priya?", wait_ms: 30_000 },
    } as ReturnType<typeof draftedCard>;
    const compose = await drafted([confirmable]);
    const approve = () =>
      (compose.engine.reading = {
        verb: "approve",
        phrase_ids: [],
        words: null,
        amount: null,
        currency: null,
        book: null,
      });
    approve();
    await say(compose, "send it");

    // Its state moved on (the money research, say), its words and what it does did not.
    compose.engine.send("approval.update", {
      card: { ...confirmable, state_revision: 2 } as ReturnType<typeof draftedCard>,
    });
    await settle();
    expect(shownCard(compose)?.confirm).toMatchObject({ question: "Send it to Priya?" });

    approve();
    await say(compose, "yes");
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "spoken" },
    ]);
  });
});

// F3 (SAFETY-READ-B1): the pill's send key names who it reaches as the card now reads; a card
// changed to reach someone else, its summary the same, re-reads the key.
it("the send key follows the card's recipient when the engine changes it", async () => {
  vi.useFakeTimers();
  try {
    const email = draftedCard({ kind: "email.send", yes_word: "Send", yes_key: "Send to Priya" });
    const compose = await drafted([email]);
    expect(shownCard(compose)?.yesKey).toBe("Send to Priya");
    compose.engine.send("approval.update", {
      card: { ...email, yes_key: "Send to Sam", content_revision: 2 },
    });
    await settle();
    expect(shownCard(compose)?.yesKey).toBe("Send to Sam");
  } finally {
    vi.useRealTimers();
  }
});
