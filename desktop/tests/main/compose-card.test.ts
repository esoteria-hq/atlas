// The card a Compose press drafted, decided in the capsule.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  type ComposeAppActResult,
  RPC_ERROR_CODES,
  type Worth,
} from "../../src/contract/generated";
import { setAsideWords } from "../../src/shared/card-outcome";
import { draftedCard, SET_ASIDE_UNTIL } from "./compose-harness";
import { settle, say, drafted, shownCard } from "./compose-card-press";

const NO_FIELDS: Omit<ComposeAppActResult, "verb"> = {
  phrase_ids: [],
  words: null,
  amount: null,
  currency: null,
  book: null,
};

const LOOKED_AT_CHROME = {
  mark: "eye",
  words: "Google Chrome",
  label: "Atlas looked at Google Chrome",
} as const;

describe("the card a Compose press drafted", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("shows in the answer, waiting for the rep's click", async () => {
    const compose = await drafted();

    expect(compose.capsule.view).toEqual({
      seen: LOOKED_AT_CHROME,
      kind: "answer",
      app: "Google Chrome",
      text: "",
      insertable: false,
      line: "Drafted. It's waiting for you in Needs you.",
      card: {
        id: "card-1",
        summary: "Invite priya@acme.com: Thursday 3pm",
        clickOnly: false,
        yes: "Book",
        outcome: null,
        waiting: true,
        asked: true,
        book: null,
        figure: null,
      },
    });
  });

  it("a send's key names who it reaches, its yes word kept for what is said", async () => {
    const email = draftedCard({ kind: "email.send", yes_word: "Send", yes_key: "Send to Sam" });
    const compose = await drafted([email]);

    expect(shownCard(compose)).toMatchObject({ yes: "Send", yesKey: "Send to Sam" });
  });

  it("Approve decides it at once, with no Undo", async () => {
    const compose = await drafted();

    compose.controller.decidePressed("card-1", "approve");
    await settle();

    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "pressed" },
    ]);
  });

  it("a spoken approve while the card shows decides that card at once, as spoken", async () => {
    const compose = await drafted();
    compose.engine.reading = {
      verb: "approve",
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };

    await say(compose, "Approve it.");

    expect(compose.engine.appActs).toEqual(["Approve it."]);
    expect(compose.engine.appActYes).toEqual(["Book"]);
    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "spoken" },
    ]);
  });

  it("a spoken not now sets the card aside at once, even with Atlas's window in front", async () => {
    const compose = await drafted();
    compose.atlasInFront(true);
    compose.engine.reading = {
      verb: "not_now",
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };

    await say(compose, "Not now.");
    await settle();

    expect(compose.atlasWindow.handed).toEqual([]);
    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "not_now", by: "spoken" },
    ]);
  });

  it("a spoken approve on a click-only card answers that it needs a click", async () => {
    const compose = await drafted([draftedCard({ kind: "credits.spend", click_only: true })]);
    compose.engine.reading = {
      verb: "approve",
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };

    await say(compose, "Approve it.");
    await settle();

    expect(compose.engine.decisions).toEqual([]);
    expect(shownCard(compose)).toMatchObject({
      outcome: "This one needs a click.",
      waiting: true,
    });
  });

  it("words that aren't a yes or a no on the card run as an ordinary press", async () => {
    const compose = await drafted();
    compose.engine.reading = {
      verb: "none",
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };

    await say(compose, "What's on Thursday?");

    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "invite Priya for Thursday at 3",
      "What's on Thursday?",
    ]);
    expect(compose.engine.decisions).toEqual([]);
  });

  it("a change said to the card rewrites that card, which still waits: one card, never a second", async () => {
    const email = { kind: "email.send" as const, summary: "Email to priya@acme.com: Thursday" };
    const compose = await drafted([draftedCard(email)]);
    compose.engine.reading = {
      verb: "revise",
      phrase_ids: [],
      words: "make it shorter",
      amount: null,
      currency: null,
      book: null,
    };
    compose.engine.rewrite = { summary: "Email to priya@acme.com: Thu" };
    let rewritten: () => void = () => undefined;
    compose.engine.reviseWait = new Promise((done) => (rewritten = done));

    await say(compose, "Make it shorter.");

    expect(compose.engine.revisions).toEqual([{ card: "card-1", words: "make it shorter" }]);
    expect(shownCard(compose)).toMatchObject({
      outcome: "Heard “make it shorter”. Changing it…",
      waiting: false,
    });
    rewritten();
    await settle();
    expect(shownCard(compose)).toEqual({
      id: "card-1",
      summary: "Email to priya@acme.com: Thu",
      clickOnly: false,
      yes: "Book",
      outcome: "Changed. It waits for your yes.",
      waiting: true,
      asked: true,
      book: null,
      figure: null,
    });
    expect(compose.capsule.cues.at(-1)).toBe("success");
    expect(compose.engine.presses).toHaveLength(1);
    expect(compose.engine.decisions).toEqual([]);
  });

  it("the rewritten card is the one a yes then decides", async () => {
    const compose = await drafted([draftedCard({ kind: "email.send", summary: "Email to Priya" })]);
    compose.engine.reading = {
      verb: "revise",
      phrase_ids: [],
      words: "say Thursday instead",
      amount: null,
      currency: null,
      book: null,
    };
    await say(compose, "say Thursday instead");
    compose.engine.reading = {
      verb: "approve",
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };

    await say(compose, "approve");
    await settle();

    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "spoken" },
    ]);
    expect(compose.engine.presses).toHaveLength(1);
  });

  it("a change that makes the card reach many leaves it needing a click", async () => {
    const compose = await drafted([draftedCard({ kind: "email.send", summary: "Email to Priya" })]);
    compose.engine.reading = {
      verb: "revise",
      phrase_ids: [],
      words: "add the whole team",
      amount: null,
      currency: null,
      book: null,
    };
    compose.engine.rewrite = { click_only: true };

    await say(compose, "add the whole team");

    expect(shownCard(compose)).toMatchObject({ clickOnly: true, waiting: true });
  });

  it("a change Atlas can't make says why in the engine's words, and the card still waits", async () => {
    const compose = await drafted([draftedCard({ kind: "email.send", summary: "Email to Priya" })]);
    compose.engine.reading = {
      verb: "revise",
      phrase_ids: [],
      words: "make it rhyme",
      amount: null,
      currency: null,
      book: null,
    };
    compose.engine.reviseRefusal = Object.assign(
      new Error(
        "Atlas couldn't make that change. The draft is as it was: try saying it another way.",
      ),
      { code: RPC_ERROR_CODES.INVALID_PARAMS },
    );

    await say(compose, "make it rhyme");

    expect(shownCard(compose)).toMatchObject({
      outcome:
        "Atlas couldn't make that change. The draft is as it was: try saying it another way.",
      waiting: true,
    });
    expect(compose.capsule.cues.at(-1)).toBe("error");
    expect(compose.engine.presses).toHaveLength(1);
  });

  it("its figure said to the card sets what it's worth at once, and it still waits", async () => {
    const compose = await drafted([draftedCard({ kind: "email.send", summary: "Email to Priya" })]);
    compose.engine.reading = {
      verb: "value",
      phrase_ids: [],
      words: null,
      amount: 30_000,
      currency: "USD",
      book: "grow",
    };

    await say(compose, "It's worth 30k.");
    await settle();

    expect(compose.engine.figures).toEqual([
      { card: "card-1", amount_cents: 3_000_000, currency: "USD", book: "grow" },
    ]);
    expect(shownCard(compose)).toMatchObject({
      outcome: "Set to $30,000. It waits for your yes.",
      waiting: true,
    });
    expect(compose.capsule.cues.at(-1)).toBe("success");
    expect(compose.engine.presses).toHaveLength(1);
  });

  it("a figure said with no currency goes without one, for the engine to give it the deal's", async () => {
    const compose = await drafted([draftedCard({ kind: "email.send", summary: "Email to Priya" })]);
    compose.engine.reading = {
      verb: "value",
      phrase_ids: [],
      words: null,
      amount: 200,
      currency: null,
      book: null,
    };

    await say(compose, "it's worth 200 dollars");

    await settle();
    expect(compose.engine.figures).toEqual([{ card: "card-1", amount_cents: 20_000 }]);
  });

  it("“forget my figure” takes the user's figure back at once, and the card still waits", async () => {
    const yours: Worth = {
      deal_id: "companies/acme.md#Acme pilot",
      amount_cents: 3_000_000,
      currency: "USD",
      book: "grow",
      basis: "Acme pilot",
      how: "You said it's worth $30,000",
      source: "You said",
      by: "rep",
    };
    const compose = await drafted([draftedCard({ kind: "email.send", value: yours })]);
    compose.engine.reading = { ...NO_FIELDS, verb: "forget_figure" };

    await say(compose, "Forget my figure.");
    await settle();

    expect(compose.engine.figures).toEqual([{ card: "card-1", amount_cents: null }]);
    expect(shownCard(compose)).toMatchObject({
      outcome: "Forgot your figure. It waits for your yes.",
      waiting: true,
    });
    expect(compose.capsule.cues.at(-1)).toBe("success");
  });

  it("“forget my figure” on a card with no figure of the user's is refused, and nothing is sent", async () => {
    const compose = await drafted([draftedCard({ kind: "email.send" })]);
    compose.engine.reading = { ...NO_FIELDS, verb: "forget_figure" };

    await say(compose, "Forget my figure.");
    await settle();

    expect(compose.engine.figures).toEqual([]);
    expect(shownCard(compose)).toMatchObject({
      outcome: "No figure of yours on this card.",
      waiting: true,
    });
    expect(compose.capsule.cues.at(-1)).toBe("error");
    expect(compose.engine.presses).toHaveLength(1);
  });

  it("“forget my figure” on a payment says a payment has no worth, and nothing is sent", async () => {
    const charge = { shop: "SaaStr", amount: "$399.00", method: "Visa ending 4242" };
    const compose = await drafted([draftedCard({ kind: "finance.buy", charge })]);
    compose.engine.reading = { ...NO_FIELDS, verb: "forget_figure" };

    await say(compose, "Forget my figure.");
    await settle();

    expect(compose.engine.figures).toEqual([]);
    expect(shownCard(compose)).toMatchObject({
      outcome: "A payment has no worth to set.",
      waiting: true,
    });
  });

  it("a figure the engine refuses says why, and the card still waits", async () => {
    const compose = await drafted([draftedCard({ kind: "credits.spend", click_only: true })]);
    compose.engine.reading = {
      verb: "value",
      phrase_ids: [],
      words: null,
      amount: 30_000,
      currency: "USD",
      book: null,
    };
    compose.engine.valueRefusal = Object.assign(
      new Error("A spend or a purchase has no worth to set."),
      { code: RPC_ERROR_CODES.INVALID_PARAMS },
    );

    await say(compose, "it's worth 30k");
    await settle();

    expect(compose.engine.figures).toEqual([
      { card: "card-1", amount_cents: 3_000_000, currency: "USD" },
    ]);
    expect(shownCard(compose)).toMatchObject({
      outcome: "Atlas couldn't set your figure. A spend or a purchase has no worth to set.",
      waiting: true,
    });
    expect(compose.capsule.cues.at(-1)).toBe("error");
  });

  it("show me the next one runs as an ordinary follow-up press", async () => {
    const compose = await drafted();
    compose.engine.reading = {
      verb: "next",
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };

    await say(compose, "show me the next one");

    expect(compose.engine.presses.map((each) => each.instruction)).toEqual([
      "invite Priya for Thursday at 3",
      "show me the next one",
    ]);
    expect(compose.engine.revisions).toEqual([]);
  });

  it("verify-atlas's say on the card resolves with the card as it then reads", async () => {
    const compose = await drafted([draftedCard({ kind: "email.send", summary: "Email to Priya" })]);
    compose.engine.reading = {
      verb: "revise",
      phrase_ids: [],
      words: "make it shorter",
      amount: null,
      currency: null,
      book: null,
    };

    const said = await compose.controller.said("make it shorter");

    expect(said).toEqual({
      went: "card",
      card: expect.objectContaining({ outcome: "Changed. It waits for your yes.", waiting: true }),
    });
    expect(compose.atlasWindow.handed).toEqual([]);
  });

  it("Approve goes at once; then the card leaves on the check alone, saying nothing", async () => {
    const compose = await drafted();

    compose.controller.decidePressed("card-1", "approve");
    await settle();

    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "pressed" },
    ]);
    expect(compose.capsule.cues.at(-1)).toBe("success");
    expect(compose.capsule.view).toEqual({ kind: "done", words: null });
  });

  it("Not now sets it aside until the morning and says when it comes back", async () => {
    const compose = await drafted();

    compose.controller.decidePressed("card-1", "not_now");
    await settle();

    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "not_now", by: "pressed" },
    ]);
    expect(shownCard(compose)).toMatchObject({
      outcome: setAsideWords(SET_ASIDE_UNTIL),
      waiting: false,
    });
    expect(compose.capsule.cues.at(-1)).toBe("success");
  });

  it("a spoken dismiss dismisses it for good", async () => {
    const compose = await drafted();
    compose.engine.reading = {
      verb: "dismiss",
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };

    await say(compose, "Dismiss it.");
    await settle();

    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "dismiss", by: "spoken" },
    ]);
    expect(compose.capsule.view).toEqual({ kind: "done", words: null });
  });

  it("a card already decided elsewhere says so and offers nothing more", async () => {
    const compose = await drafted();
    compose.engine.decideRefusal = Object.assign(new Error("already decided"), {
      code: RPC_ERROR_CODES.ALREADY_DECIDED,
    });

    compose.controller.decidePressed("card-1", "approve");
    await settle();

    expect(shownCard(compose)).toMatchObject({
      outcome: "Already decided in Needs you.",
      waiting: false,
    });
  });

  it("a decision that never reached Atlas says so, and the card still waits for a click", async () => {
    const compose = await drafted();
    compose.engine.decideRefusal = new Error("socket closed");

    compose.controller.decidePressed("card-1", "approve");
    await settle();

    expect(shownCard(compose)).toMatchObject({
      outcome: "Atlas can't be reached.",
      waiting: true,
    });
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(compose.engine.decisions).toHaveLength(2);
  });

  it("a second click while the first is on its way decides nothing more", async () => {
    const compose = await drafted();

    compose.controller.decidePressed("card-1", "approve");
    compose.controller.decidePressed("card-1", "dismiss");
    await settle();

    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "approve", by: "pressed" },
    ]);
  });

  it("a click-only card opens in Approvals, with that card lit, and is never approved here", async () => {
    const compose = await drafted([draftedCard({ kind: "credits.spend", click_only: true })]);
    expect(shownCard(compose)).toMatchObject({ clickOnly: true, waiting: true });

    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(compose.engine.decisions).toEqual([]);

    compose.controller.openApprovalsPressed("card-1");

    expect(compose.openedApprovals).toEqual(["card-1"]);
    expect(compose.capsule.view).toEqual({ kind: "hidden" });
  });

  it("Not now still sets a click-only card aside", async () => {
    const compose = await drafted([draftedCard({ kind: "credits.spend", click_only: true })]);

    compose.controller.decidePressed("card-1", "not_now");
    await settle();

    expect(compose.engine.decisions).toEqual([
      { card: "card-1", decision: "not_now", by: "pressed" },
    ]);
  });

  it("of several cards, shows the first and says how many more wait in Approvals", async () => {
    const compose = await drafted([
      draftedCard(),
      draftedCard({ id: "card-2", summary: "Email to Priya" }),
      draftedCard({ id: "card-3", summary: "Slack to #acme" }),
    ]);

    expect(compose.capsule.view).toMatchObject({
      line: "Drafted 3. The other 2 wait in Needs you.",
      card: { id: "card-1" },
    });
  });

  it("of two cards, says the other one waits", async () => {
    const compose = await drafted([draftedCard(), draftedCard({ id: "card-2" })]);

    expect(compose.capsule.view).toMatchObject({
      line: "Drafted 2. The other one waits in Needs you.",
    });
  });

  it("of three cards, one decided in Approvals while the run works, counts all it drafted", async () => {
    const compose = await drafted(
      [
        draftedCard(),
        draftedCard({ id: "card-2", summary: "Email to Priya" }),
        draftedCard({ id: "card-3", summary: "Slack to #acme" }),
      ],
      (engine) => engine.send("approval.update", { card: draftedCard({ status: "sending" }) }),
    );

    expect(compose.capsule.view).toMatchObject({
      line: "Drafted 3, 1 already decided. The other one waits in Needs you.",
      card: { id: "card-2" },
    });
  });

  it("a decision for a card the capsule isn't showing is ignored", async () => {
    const compose = await drafted();

    compose.controller.decidePressed("card-9", "approve");
    compose.controller.openApprovalsPressed("card-9");
    await settle();

    expect(compose.engine.decisions).toEqual([]);
    expect(compose.openedApprovals).toEqual([]);
  });

  it("a card decided in Approvals while the run works isn't offered when it ends", async () => {
    const compose = await drafted([draftedCard()], (engine) =>
      engine.send("approval.update", { card: draftedCard({ status: "sending" }) }),
    );

    expect(compose.capsule.view).toEqual({
      seen: LOOKED_AT_CHROME,
      kind: "answer",
      app: "Google Chrome",
      text: "",
      insertable: false,
      line: "Already decided in Needs you.",
    });
  });

  it("a card changed while the run works shows as it now reads", async () => {
    const compose = await drafted([draftedCard()], (engine) =>
      engine.send("approval.update", {
        card: draftedCard({ summary: "Invite priya@acme.com: Friday 10am", edited: true }),
      }),
    );

    expect(shownCard(compose)).toMatchObject({
      id: "card-1",
      summary: "Invite priya@acme.com: Friday 10am",
      waiting: true,
    });
  });

  it("of two cards, one set aside in Approvals while the run works leaves the other to show", async () => {
    const backLater = Date.now() / 1000 + 3_600;
    const compose = await drafted(
      [draftedCard(), draftedCard({ id: "card-2", summary: "Email to Priya" })],
      (engine) =>
        engine.send("approval.update", {
          card: draftedCard({ lifecycle: { status: "pending", set_aside_until: backLater } }),
        }),
    );

    expect(compose.capsule.view).toMatchObject({
      line: "Drafted 2, 1 already decided. This one waits in Needs you.",
      card: { id: "card-2", summary: "Email to Priya", waiting: true },
    });
  });

  it("a card decided in Approvals while the answer shows it stops offering it and says so", async () => {
    const compose = await drafted();

    compose.engine.send("approval.update", { card: draftedCard({ status: "sending" }) });

    expect(shownCard(compose)).toMatchObject({
      outcome: "Already decided in Needs you.",
      waiting: false,
    });
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    expect(compose.engine.decisions).toEqual([]);
  });

  it("a card set aside in Approvals while the answer shows it stops offering it and says so", async () => {
    const compose = await drafted();

    compose.engine.send("approval.update", {
      card: draftedCard({
        lifecycle: { status: "pending", set_aside_until: Date.now() / 1000 + 3_600 },
      }),
    });

    expect(shownCard(compose)).toMatchObject({
      outcome: "Already decided in Needs you.",
      waiting: false,
    });
  });

  it("a card revised in Approvals while the answer shows it shows as it now reads, still waiting", async () => {
    const compose = await drafted();

    compose.engine.send("approval.update", {
      card: draftedCard({ summary: "Invite priya@acme.com: Friday 10am", edited: true }),
    });

    expect(shownCard(compose)).toMatchObject({
      summary: "Invite priya@acme.com: Friday 10am",
      waiting: true,
    });
  });

  it("the capsule's yes on a card revised in Approvals is made on the version it shows", async () => {
    const compose = await drafted();
    compose.engine.send("approval.update", {
      card: draftedCard({ summary: "Invite priya@acme.com: Friday 10am", content_revision: 2 }),
    });

    compose.controller.decidePressed("card-1", "approve");
    await settle();

    expect(compose.engine.decidedRevisions).toEqual([2]);
  });

  it("the capsule's own yes ends as it does, its update heard before the answer", async () => {
    const compose = await drafted();
    let answer: () => void = () => undefined;
    compose.engine.decideWait = new Promise((resolve) => (answer = resolve));
    compose.controller.decidePressed("card-1", "approve");
    await settle();

    compose.engine.send("approval.update", { card: draftedCard({ status: "sending" }) });
    answer();
    await settle();

    expect(compose.capsule.views).not.toContainEqual(
      expect.objectContaining({
        card: expect.objectContaining({ outcome: "Already decided in Needs you." }),
      }),
    );
    expect(compose.capsule.view).toEqual({ kind: "done", words: null });
  });

  it("the capsule's own Not now says when it comes back, its update heard before the answer", async () => {
    const compose = await drafted();
    let answer: () => void = () => undefined;
    compose.engine.decideWait = new Promise((resolve) => (answer = resolve));
    compose.controller.decidePressed("card-1", "not_now");
    await settle();

    compose.engine.send("approval.update", {
      card: draftedCard({
        lifecycle: { status: "pending", set_aside_until: Date.now() / 1000 + 3_600 },
      }),
    });
    answer();
    await settle();

    expect(shownCard(compose)).toMatchObject({
      outcome: setAsideWords(SET_ASIDE_UNTIL),
      waiting: false,
    });
  });

  it("the capsule's own Not now says when it comes back, its update heard after the answer", async () => {
    const compose = await drafted();
    compose.controller.decidePressed("card-1", "not_now");
    await settle();

    compose.engine.send("approval.update", {
      card: draftedCard({
        lifecycle: { status: "pending", set_aside_until: Date.now() / 1000 + 3_600 },
      }),
    });

    expect(shownCard(compose)).toMatchObject({
      outcome: setAsideWords(SET_ASIDE_UNTIL),
      waiting: false,
    });
  });

  it("hears its card change only while the capsule shows it", async () => {
    const compose = await drafted();
    expect(compose.engine.cardListening).toBe(1);

    compose.controller.closePressed();

    expect(compose.engine.cardListening).toBe(0);
  });

  it("the capsule's own yes ends as it does, its update heard after the answer", async () => {
    const compose = await drafted();
    compose.controller.decidePressed("card-1", "approve");
    await settle();
    const shown = compose.capsule.views.length;

    compose.engine.send("approval.update", { card: draftedCard({ status: "sending" }) });

    expect(compose.capsule.view).toEqual({ kind: "done", words: null });
    expect(compose.capsule.views).toHaveLength(shown);
  });

  it("stops hearing its card once a follow-up press moves the capsule on", async () => {
    const compose = await drafted();
    compose.engine.reading = {
      verb: "next",
      phrase_ids: [],
      words: null,
      amount: null,
      currency: null,
      book: null,
    };

    await say(compose, "show me the next one");

    expect(compose.engine.cardListening).toBe(0);
  });
});
