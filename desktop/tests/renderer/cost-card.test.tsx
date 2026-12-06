// The cost card, in the chat and on the Approvals page: what Atlas would spend the rep's credits
// on (the list, the estimate and the balance on one line), a click on its words to change how many
// only, then what came back and the credits spent (never a status line); and one that runs an app's
// action (the app, the action, what it runs on, the estimate and the balance), with no Edit.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  AppActionOutcome,
  AppActionSpend,
  ApprovalCard,
  CreditSpend,
  SpendOutcome,
} from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, openSettled } from "./open-session";
import { openMainWindow, railTo } from "./open-main-window";

const EMAILS: CreditSpend = {
  app: "Apollo",
  action: "Get work emails",
  prospect_list: "Sustainability heads",
  count: 200,
  most: 200,
  unit: "people",
  credits_each: 1,
  estimated_credits: 200,
  balance: 1250,
  left_out: 0,
  warnings: [],
  outcome: null,
};

const SPEND: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "credits.spend",
  account: "rowan@example.com",
  summary: "Get emails from Apollo for “Sustainability heads”",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  browser: null,
  finance: null,
  purchase: null,
  spend: EMAILS,
  app_action: null,
  app_launch: null,
  campaign: null,
  proposed_at: 1_791_558_000,
  click_only: true,
  yes_word: "Spend credits",
  place: "approvals",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: SPEND.summary });

async function proposed(engine: FakeEngine, proposing: ApprovalCard = SPEND) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Get their emails{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "prospects_enrich", {});
    run.toolComplete("call-1", "prospects_enrich", true, "Proposed: waiting for the rep.");
    run.proposeCard("call-1", { ...proposing, session_id: run.sessionId });
    run.complete("It's waiting for your approval.");
  });
  return { ...opened, run };
}

const done: SpendOutcome = {
  said: "Looked up 200 people: found 163 emails, 163 credits spent.",
  credits_spent: 163,
  balance: 1087,
};

describe("the cost card", () => {
  it("shows the list, the estimate and the balance on one line, with Deny and its yes", async () => {
    await proposed(new FakeEngine());

    expect(card()).toHaveTextContent("Sustainability heads · about 200 credits of your 1,250");
    expect(card()).not.toHaveTextContent("Action Get work emails");
    for (const name of ["Spend credits", "Deny"])
      expect(within(card()).getByRole("button", { name })).toBeEnabled();
    expect(within(card()).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("says how many people the rep left out were dropped from the list first", async () => {
    await proposed(new FakeEngine(), { ...SPEND, spend: { ...EMAILS, left_out: 3 } });

    expect(card()).toHaveTextContent("3 people you left out were dropped from the list first.");
  });

  it("names no balance when it is unknown, with the engine's warnings", async () => {
    await proposed(new FakeEngine(), {
      ...SPEND,
      spend: {
        ...EMAILS,
        balance: null,
        warnings: ["Apollo didn't say how many credits you have left."],
      },
    });

    expect(card()).toHaveTextContent("Sustainability heads · about 200 credits");
    expect(card()).not.toHaveTextContent("of your");
    const warnings = within(card()).getByRole("list", { name: "Before you say yes" });
    expect(warnings).toHaveTextContent("Apollo didn't say how many credits you have left.");
  });

  it("a click on its words changes how many, the estimate following, and its yes sends just the count", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByText(/^Sustainability heads · about/));
    const howMany = within(card()).getByRole("spinbutton", { name: "How many" });
    await user.clear(howMany);
    await user.type(howMany, "20");
    expect(card()).toHaveTextContent("Estimate about 20 credits");
    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-1", decision: "approve", by: "pressed", edits: { count: 20 } },
      ]),
    );
    await waitFor(() =>
      expect(card()).toHaveTextContent("Sustainability heads · about 20 credits"),
    );
  });

  it("won't approve a count over the list or over the balance", async () => {
    const { user } = await proposed(new FakeEngine(), {
      ...SPEND,
      spend: { ...EMAILS, balance: 50 },
    });

    await user.click(within(card()).getByText(/^Sustainability heads · about/));
    const howMany = within(card()).getByRole("spinbutton", { name: "How many" });
    await user.clear(howMany);
    await user.type(howMany, "201");
    expect(within(card()).getByRole("button", { name: "Spend credits" })).toBeDisabled();
    await user.clear(howMany);
    await user.type(howMany, "60");
    expect(within(card()).getByRole("button", { name: "Spend credits" })).toBeDisabled();
    expect(card()).toHaveTextContent("More than the 50 credits you have left.");
    await user.clear(howMany);
    await user.type(howMany, "50");
    expect(within(card()).getByRole("button", { name: "Spend credits" })).toBeEnabled();
  });

  it("once spent shows what came back and the credits spent, with a compact outcome", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(card()).not.toHaveTextContent("Spending…");
    await engineDoes(() => engine.settleSpend("card-1", "sent", done));
    await openSettled(card());

    expect(card()).not.toHaveTextContent("Done.");
    expect(card()).toHaveTextContent(done.said);
    expect(card()).toHaveTextContent("Balance now 1,087 credits");
  });

  it("a spend that stopped keeps the failure reason on its card", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);
    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));
    const outOfCredits = "Apollo said: You don't have enough credits.";

    await engineDoes(() =>
      engine.settleSpend("card-1", "failed", { ...done, said: "…" }, outOfCredits),
    );
    expect(card()).toHaveTextContent("enough credits");
  });

  it("shows a Clay research by companies, and once it goes says nothing of how it goes", async () => {
    const engine = new FakeEngine();
    const research: ApprovalCard = {
      ...SPEND,
      account: "Acme Research",
      summary: "Research “Sustainability heads” in Clay",
      spend: {
        ...EMAILS,
        app: "Clay",
        action: "Research each company: “Does this company buy carbon credits?”",
        count: 120,
        most: 120,
        unit: "companies",
        credits_each: 3,
        estimated_credits: 360,
      },
    };
    const { user } = await proposed(engine, research);
    const researchCard = () => screen.getByRole("region", { name: research.summary });

    expect(researchCard()).toHaveTextContent(
      "Sustainability heads · about 360 credits of your 1,250",
    );
    await user.click(within(researchCard()).getByRole("button", { name: "Spend credits" }));

    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    expect(researchCard()).not.toHaveTextContent("Researching in Clay");
  });

  it("Deny spends nothing and says nothing", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Deny" }));

    await waitFor(() => expect(within(card()).queryByRole("button", { name: "Deny" })).toBeNull());
    expect(card()).not.toHaveTextContent("Dismissed.");
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-1", decision: "dismiss", by: "pressed" },
    ]);
  });

  it("waits on the Approvals page, open there, and leaves it once its yes goes", async () => {
    const engine = new FakeEngine();
    engine.cards.set(SPEND.id, structuredClone(SPEND));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    // Every waiting card is open on the page (no row to expand): its header names the app alone
    // and what it does, then exactly what would go out.
    await screen.findByRole("region", { name: SPEND.summary });
    expect(card()).toHaveTextContent(/^Apollo/);
    expect(card()).not.toHaveTextContent("Apollo · Credits");
    expect(within(card()).getByRole("heading", { name: SPEND.summary })).toBeVisible();
    expect(card()).toHaveTextContent("about 200 credits");
    await user.click(within(card()).getByRole("button", { name: "Spend credits" }));
    await act(async () => engine.settleSpend("card-1", "failed", null, "Apollo said: No."));

    await waitFor(() => expect(screen.queryByRole("region", { name: SPEND.summary })).toBeNull());
    expect(screen.queryByText(/Not done/)).toBeNull();
  });
});

const FIND_PRIYA: AppActionSpend = {
  app: "Hunter",
  action: "Email-Finder",
  runs_on: [
    { name: "domain", value: "acme.com" },
    { name: "full_name", value: "Priya Shah" },
  ],
  estimated_credits: 1,
  up_to: true,
  balance: 2380,
  warnings: [],
  outcome: null,
};

const APP_SPEND: ApprovalCard = {
  ...SPEND,
  id: "card-2",
  summary: "Run Email-Finder in Hunter",
  spend: null,
  app_action: FIND_PRIYA,
};

const appCard = () => screen.getByRole("region", { name: APP_SPEND.summary });

const found: AppActionOutcome = {
  said: "Ran Email-Finder in Hunter: about 1 credit spent.",
  answer: '{"data": {"email": "priya@acme.com", "score": 97}}',
  credits_spent: 1,
  balance: 2379,
};

describe("the cost card for an app action", () => {
  it("shows the app, the action, what it runs on, the estimate and the balance, with no Edit", async () => {
    await proposed(new FakeEngine(), APP_SPEND);

    expect(appCard()).toHaveTextContent("Action Email finder");
    expect(appCard()).toHaveTextContent("domain acme.com");
    expect(appCard()).toHaveTextContent("full_name Priya Shah");
    expect(appCard()).toHaveTextContent("Estimate up to 1 credit");
    expect(appCard()).toHaveTextContent("Balance 2,380 credits");
    for (const name of ["Spend credits", "Deny"])
      expect(within(appCard()).getByRole("button", { name })).toBeEnabled();
    expect(within(appCard()).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("says a charge made every time as it is", async () => {
    const verify: ApprovalCard = {
      ...APP_SPEND,
      app_action: { ...FIND_PRIYA, action: "Email-Verifier", estimated_credits: 0.5, up_to: false },
    };
    await proposed(new FakeEngine(), verify);

    expect(appCard()).toHaveTextContent("Action Email verifier");
    expect(appCard()).toHaveTextContent("Estimate 0.5 credits");
  });

  it("says when the estimate and the balance are unknown, with the engine's warnings", async () => {
    await proposed(new FakeEngine(), {
      ...APP_SPEND,
      app_action: {
        ...FIND_PRIYA,
        action: "Find-People",
        estimated_credits: null,
        up_to: false,
        balance: null,
        warnings: [
          "Atlas doesn't know what Hunter's Find-People costs, so it can't estimate it.",
          "Hunter didn't say how many credits you have left.",
        ],
      },
    });

    expect(appCard()).toHaveTextContent("Estimate unknown");
    expect(appCard()).toHaveTextContent("Balance unknown");
    const warnings = within(appCard()).getByRole("list", { name: "Before you say yes" });
    expect(warnings).toHaveTextContent("Atlas doesn't know what Hunter's Find-People costs");
  });

  it("once it ran shows what came back, the credits spent and the balance after, no status line", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, APP_SPEND);

    await user.click(within(appCard()).getByRole("button", { name: "Spend credits" }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    await engineDoes(() => engine.settleAppAction("card-2", "sent", found));
    await openSettled(appCard());

    expect(appCard()).not.toHaveTextContent(/Spending…|Done\./);
    expect(appCard()).toHaveTextContent(found.said);
    expect(within(appCard()).getByLabelText("What came back")).toHaveTextContent("priya@acme.com");
    expect(appCard()).toHaveTextContent("Balance now 2,379 credits");
    expect(engine.decisions).toMatchObject([
      { approval_id: "card-2", decision: "approve", by: "pressed" },
    ]);
  });

  it("waits on the Approvals page and leaves it once its yes goes, however it went", async () => {
    const engine = new FakeEngine();
    engine.cards.set(APP_SPEND.id, structuredClone(APP_SPEND));
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    // Every waiting card is open on Approvals (brand v5): no row to press first.
    await screen.findByRole("region", { name: APP_SPEND.summary });
    expect(appCard()).toHaveTextContent("Estimate up to 1 credit");
    await user.click(within(appCard()).getByRole("button", { name: "Spend credits" }));
    const refused = "Hunter said: You don't have enough credits. No credits were spent.";
    await act(async () => engine.settleAppAction("card-2", "failed", null, refused));

    await waitFor(() =>
      expect(screen.queryByRole("region", { name: APP_SPEND.summary })).toBeNull(),
    );
    expect(screen.queryByText(/Not done/)).toBeNull();
  });
});
