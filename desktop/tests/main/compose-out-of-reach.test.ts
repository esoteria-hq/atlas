// One phrase and one clock for "out of reach", in the capsule too (FIX-SPEC-PILL-2 P-R202). The
// capsule says `Atlas can't be reached.` wherever it said the same fact another way, and a card
// waiting while main's connection has been down for 2 s (the window's own clock) waits as the
// window's main keys do: its line says so, a click or a spoken word decides nothing, and when Atlas
// is back its keys return with nothing queued or replayed.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RPC_ERROR_CODES, type ComposeAppActResult } from "../../src/contract/generated";
import { NOTICES as COMPOSE_NOTICES } from "../../src/main/compose/controller";
import { UNREACHABLE } from "../../src/main/compose/capsule-words";
import { NOTICES } from "../../src/main/listening";
import type { CapsuleView } from "../../src/preload/bridge";
import { NotSentError } from "../../src/shared/engine-client";
import { NOT_SENT, OUT_OF_REACH, SAY_OUT_OF_REACH_MS } from "../../src/shared/reach";
import { composeHarness, draftedCard } from "./compose-harness";

const settle = () => vi.advanceTimersByTimeAsync(0);
type Harness = ReturnType<typeof composeHarness>;

async function drafted(): Promise<Harness> {
  const compose = composeHarness();
  compose.voice.final = async () => "invite Priya for Thursday at 3";
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
  compose.engine.send("approval.request", { card: draftedCard() });
  compose.engine.answer("It's waiting for your approval.");
  return compose;
}

async function say(compose: Harness, words: string, verb: ComposeAppActResult["verb"]) {
  compose.engine.reading = {
    verb,
    phrase_ids: [],
    words: null,
    amount: null,
    currency: null,
    book: null,
  };
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

const card = (compose: Harness) =>
  (compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined)?.card;

describe("one phrase for out of reach (P-R202)", () => {
  it("is the window's, once, in shared code", () => {
    expect(OUT_OF_REACH).toBe("Atlas can't be reached.");
    expect(SAY_OUT_OF_REACH_MS).toBe(2_000);
    expect(NOTICES.serverDown).toBe(OUT_OF_REACH);
    expect(COMPOSE_NOTICES.unreachable).toBe(OUT_OF_REACH);
    expect(COMPOSE_NOTICES.lost).toBe(OUT_OF_REACH);
    expect(UNREACHABLE.text).toBe(OUT_OF_REACH);
  });

  it("no capsule or main file says it the old ways", () => {
    const files = (dir: string): string[] =>
      readdirSync(dir).flatMap((name) => {
        const path = join(dir, name);
        return statSync(path).isDirectory() ? files(path) : [path];
      });
    const found = [
      ...files(join(__dirname, "../../src/main")),
      ...files(join(__dirname, "../../src/renderer/app/capsule")),
    ].filter((path) =>
      /Check your connection|Lost the connection/.test(readFileSync(path, "utf8")),
    );
    expect(found).toEqual([]);
  });
});

describe("a card's request that never reached Atlas (P-R202)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("says Atlas can't be reached, with no error code", async () => {
    const compose = await drafted();
    compose.engine.decideRefusal = new Error("socket closed");
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(card(compose)).toMatchObject({ outcome: OUT_OF_REACH, waiting: true });
  });

  // The window says the same shared sentence for its own (card-decision-wait).
  it("a press that never left says the window's sentence: nothing was done", async () => {
    const compose = await drafted();
    compose.engine.decideRefusal = new NotSentError();
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(card(compose)).toMatchObject({ outcome: NOT_SENT, waiting: true });
    expect(NOT_SENT).toBe("Atlas couldn't be reached, so nothing was done.");
  });

  it("keeps Atlas's own words when Atlas answered with a code", async () => {
    const compose = await drafted();
    compose.engine.decideRefusal = Object.assign(new Error("busy"), {
      code: RPC_ERROR_CODES.SESSION_BUSY,
    });
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(card(compose)).toMatchObject({ outcome: "Atlas couldn't take that. Try again." });
  });
});

describe("a waiting card while Atlas is out of reach (P-R202)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("a drop healed inside 2 s changes nothing on the card", async () => {
    const compose = await drafted();
    const shown = compose.capsule.views.length;
    compose.engine.reach(false);
    await vi.advanceTimersByTimeAsync(SAY_OUT_OF_REACH_MS - 1);
    compose.engine.reach(true);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(compose.capsule.views.length).toBe(shown);
    expect(card(compose)).toMatchObject({ waiting: true, outcome: null });
    expect(card(compose)?.unreached).toBeUndefined();
  });

  it("at 2 s its keys wait and its line says so, in one update", async () => {
    const compose = await drafted();
    const shown = compose.capsule.views.length;
    compose.engine.reach(false);
    await vi.advanceTimersByTimeAsync(SAY_OUT_OF_REACH_MS);
    expect(compose.capsule.views.length).toBe(shown + 1);
    expect(card(compose)).toMatchObject({ waiting: true, unreached: true, outcome: OUT_OF_REACH });
  });

  it("a click and a spoken yes decide nothing meanwhile", async () => {
    const compose = await drafted();
    compose.engine.reach(false);
    await vi.advanceTimersByTimeAsync(SAY_OUT_OF_REACH_MS);
    compose.controller.decidePressed("card-1", "approve");
    await say(compose, "book it", "approve");
    await settle();
    expect(compose.engine.decisions).toEqual([]);
    expect(card(compose)).toMatchObject({ waiting: true, unreached: true });
  });

  it("when Atlas is back the keys return, and nothing is sent", async () => {
    const compose = await drafted();
    compose.engine.reach(false);
    await vi.advanceTimersByTimeAsync(SAY_OUT_OF_REACH_MS);
    compose.controller.decidePressed("card-1", "approve");
    compose.engine.reach(true);
    await settle();
    expect(compose.engine.decisions).toEqual([]);
    expect(card(compose)).toMatchObject({ waiting: true, outcome: null });
    expect(card(compose)?.unreached).toBeUndefined();
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(compose.engine.decisions).toHaveLength(1);
  });
});
