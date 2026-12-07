// A drafted card's confirm in the capsule.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { draftedCard } from "./compose-harness";
import { settle, say, drafted, shownCard } from "./compose-card-press";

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
