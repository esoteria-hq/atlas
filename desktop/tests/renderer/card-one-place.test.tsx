// The cards that live in one place still wear the one card layout:
// the top line first, then the title, then the
// keys, decline first and the main key last with its book's dot. In a chat: the key card, Take
// over, the saved login's new-website ask, the receipt, an info card and the Mac app card; on
// Home: a result and a stuck card. The Connect card is a row by decision
// (docs/adr/2026-10-22-a-connect-card-is-a-row-under-the-answer.md), its keys in the same order,
// and so is a saved login's fill, with no keys (`saved-login.test.tsx`).
// The key card and the Connect row keep Not now in a chat: it is the Connect card's own answer,
// telling Atlas to carry on without the app (`.scratch/card-parity/issues/12-api-key-card.md`).
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  ApprovalCard,
  ConnectCard,
  SavedLoginRow,
  TaskView,
} from "../../src/contract/generated";
import { atlasWork, routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, shownCard, cardOf, actOf } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, openSessionPage, sessionLog } from "./open-session";

const AT = new Date(2026, 10, 2, 14, 14).getTime() / 1000;
const CLOCK = "2:14 pm";

const topLineOf = (card: HTMLElement) => {
  const text = card.textContent ?? "";
  return text.slice(0, text.indexOf(within(card).getAllByRole("heading")[0]?.textContent ?? ""));
};

const MAIN = ["yes", "save", "primary"];

const keysOf = (card: HTMLElement) =>
  [...card.querySelectorAll<HTMLElement>("button, a")]
    .map((key) => key.textContent)
    .filter((words) => words !== "Details");

function inLayout(
  card: HTMLElement,
  { top, title, keys, main = true }: { top: string; title: string; keys: string[]; main?: boolean },
) {
  const text = card.textContent ?? "";
  expect(text.startsWith(top)).toBe(true);
  expect(within(card).getByRole("heading")).toHaveTextContent(title);
  expect(text.indexOf(title)).toBeGreaterThan(text.indexOf(top));
  expect(keysOf(card).slice(-keys.length)).toEqual(keys);
  if (main)
    expect(MAIN).toContain(within(card).getByRole("button", { name: keys.at(-1) }).dataset.variant);
}

type Run = Awaited<ReturnType<FakeEngine["nextRun"]>>;

async function asked(step: (engine: FakeEngine, run: Run) => void, words = "") {
  const engine = new FakeEngine();
  const { user } = await openSessionPage(engine);
  await user.type(messageBox(), "Take care of Acme{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    step(engine, run);
    run.complete(words);
  });
  return { engine, user, run };
}

const connectAsk = (sessionId: string, more: Partial<ConnectCard> = {}) => ({
  id: "connect-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  connector: "hubspot",
  name: "HubSpot",
  why: "I need HubSpot to read Acme's deal history.",
  category: "answer" as const,
  category_reason: "",
  ...more,
});

const job = (overrides: Partial<TaskView>): TaskView => ({
  steps: [],
  id: "job",
  session_id: "acme",
  instruction: "Build a list of sustainability heads",
  parent_id: null,
  status: "waiting",
  wait_reason: "children",
  result: "",
  stop_requested: false,
  iterations: 1,
  spent_usd: 0,
  reserved_usd: 0,
  created_at: 1,
  updated_at: 2,
  ...overrides,
});

const BASE: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "mac_app.use",
  account: "Your Mac",
  summary: "Atlas can see Numbers and click and type in it",
  heading: "Let Atlas use Numbers on your Mac?",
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
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  mac_app: { app: "Numbers" },
  proposed_at: 1_791_558_000,
  click_only: false,
  yes_word: "Allow",
  no_word: "Don't allow",
  always_allow: true,
  place: "chat",
  category: "answer",
};

describe("in a chat", () => {
  it("the key card", async () => {
    await asked((engine, run) => {
      run.toolStart("call-1", "ask_to_connect", {});
      run.toolComplete("call-1", "ask_to_connect", true, "Asked the user to connect Instantly.");
      engine.fixes.askToConnect(
        connectAsk(run.sessionId, {
          connector: "instantly",
          name: "Instantly",
          why: "To read your campaigns' replies.",
          key_help: {
            words: "In Instantly, open Settings, then Integrations, then API Keys.",
            link: "https://app.instantly.ai/app/settings/integrations",
          },
        }),
      );
    });

    inLayout(await screen.findByRole("region", { name: cardOf("Instantly API key") }), {
      top: "Instantly · API key",
      title: "Instantly API key",
      keys: ["Not now", "Save"],
    });
  });

  it("the Take over card", async () => {
    const engine = new FakeEngine();
    engine.tasks.set("job", job({}));
    engine.tasks.set(
      "helper",
      job({
        id: "helper",
        parent_id: "job",
        session_id: "helper-session",
        instruction: "Read LinkedIn profiles",
        wait_reason: "sign-in",
        human_control: { task_id: "helper", purpose: "sign-in", reason: "Sign in to LinkedIn" },
      }),
    );
    engine.seed(
      "acme",
      [
        ["rep", "Build a list"],
        ["atlas", "Working on it."],
      ],
      "Acme",
    );
    await openMainWindow({ engine });
    await openFromRail("Acme");

    inLayout(
      await within(sessionLog()).findByRole("region", { name: cardOf(/^Atlas needs you/) }),
      {
        top: "Cloud computer",
        title: "Atlas needs you to sign in",
        keys: ["Skip", "I'm done", "Take over"],
      },
    );
  });

  it("the saved login's ask for a new website", async () => {
    const asking: Omit<SavedLoginRow, "asked_at" | "session_id"> = {
      id: "row-1",
      tool_call_id: "call-1",
      source: "vault",
      site: "https://login.acme-widgets.example",
      title: "Acme",
      username: "dana@acme-widgets.example",
      saved_for: ["https://app.acme-widgets.example"],
      state: "asking",
      reason: "",
    };
    await asked((engine, run) => {
      run.toolStart("call-1", "browser_fill", {});
      engine.savedLogins.show({ ...asking, session_id: run.sessionId, asked_at: AT });
    });

    const card = await screen.findByRole("region", {
      name: cardOf("Also use your Acme login on login.acme-widgets.example?"),
    });
    inLayout(card, {
      top: "Saved login",
      title: "Also use your Acme login on login.acme-widgets.example?",
      keys: ["Don't allow", "Allow"],
    });
    expect(topLineOf(card)).not.toContain(CLOCK);
  });

  it("an info card", async () => {
    await asked((_, run) =>
      run.showInfoCards(
        "show",
        [
          {
            kind: "headline",
            title: "Acme raises $40M Series C",
            source: "TechCrunch",
            url: "https://techcrunch.example/acme",
            published_at: null,
            why: "Acme is in your pipeline ($22,500)",
          },
        ],
        { at: AT },
      ),
    );

    const card = await screen.findByRole("region", { name: cardOf("Acme raises $40M Series C") });
    inLayout(card, {
      top: "Headlines",
      title: "Acme raises $40M Series C",
      keys: ["Open"],
      main: false,
    });
    expect(topLineOf(card)).toBe("Headlines");
  });

  it("a product info card, with its top line like the others", async () => {
    await asked((_, run) =>
      run.showInfoCards(
        "show",
        [
          {
            kind: "product",
            name: "Jabra Evolve2 65 headset",
            url: "https://shop.example/jabra",
            price: "$219.00",
            seller: "Amazon",
            rating: 4.6,
            availability: "in stock",
          },
        ],
        { at: AT },
      ),
    );

    const card = await screen.findByRole("region", { name: cardOf("Jabra Evolve2 65 headset") });
    inLayout(card, {
      top: "Product",
      title: "Jabra Evolve2 65 headset",
      keys: ["Open"],
      main: false,
    });
    expect(topLineOf(card)).toBe("Product");
  });

  it("the receipt card", async () => {
    const { engine, user } = await asked((_, run) =>
      run.proposeCard("call-1", {
        ...structuredClone(BASE),
        session_id: run.sessionId,
        kind: "finance.buy",
        account: "priya@acme.com",
        summary: "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00",
        heading: "Allow Atlas to buy a SaaStr Annual 2027 ticket?",
        mac_app: null,
        purchase: {
          provider: "ramp",
          app: "Ramp",
          item: "SaaStr Annual 2027 ticket",
          merchant: "SaaStr",
          site: "https://saastr.example",
          amount: { amount_minor: 39900, currency: "USD", display: "$399.00" },
          lines: [],
          card: "Ramp Agent Card (Software)",
          pay_with: ["Ramp Agent Card (Software)"],
          status: null,
          test: false,
          outcome: null,
          confirmation: null,
        },
        click_only: true,
        yes_word: "Buy",
        no_word: "Dismiss",
        always_allow: false,
      }),
    );
    const purchase = await screen.findByRole("region", {
      name: cardOf("Buy SaaStr Annual 2027 ticket from SaaStr for $399.00"),
    });
    await user.click(within(purchase).getByRole("button", { name: "Buy" }));
    await engineDoes(() =>
      engine.movePurchase("card-1", "sent", {
        status: "Paid",
        receipt: {
          paid_with: "Ramp ·· 5678",
          order: "GNG-20931",
          page: "https://saastr.example/orders/GNG-20931",
        },
      }),
    );

    inLayout(screen.getByRole("region", { name: cardOf("Receipt") }), {
      top: "Receipt",
      title: "SaaStr Annual 2027 ticket",
      keys: ["Open receipt"],
      main: false,
    });
  });

  it("the Mac app card", async () => {
    await asked((_, run) =>
      run.proposeCard("call-1", { ...structuredClone(BASE), session_id: run.sessionId }),
    );

    inLayout(await screen.findByRole("region", { name: cardOf(BASE.summary) }), {
      top: "Your Mac",
      title: "Let Atlas use Numbers on your Mac?",
      keys: ["Don't allow", "Always allow", "Allow"],
    });
  });

  it("the Connect card is a row by decision, with Connect alone", async () => {
    await asked((engine, run) => {
      run.toolStart("call-1", "ask_to_connect", {});
      run.toolComplete("call-1", "ask_to_connect", true, "Asked the user to connect HubSpot.");
      engine.fixes.askToConnect(connectAsk(run.sessionId));
    });

    const row = await screen.findByRole("region", { name: cardOf("Connect HubSpot") });
    expect(keysOf(row)).toEqual(["Connect"]);
    expect(within(row).getByRole("button", { name: "Connect" })).toHaveAttribute(
      "data-variant",
      "primary",
    );
  });
});

describe("on Home", () => {
  it("a result card, a Finding: its row's description names Found and its routine, and opens in place", async () => {
    const engine = new FakeEngine();
    routineRun(engine, "monday-run", "Weekly prospects", {
      title: "Three deals went quiet",
      communication: "Contoso, Litware and Wingtip haven't replied in two weeks.",
    });
    await openMainWindow({ engine });

    const body = await shownCard("Three deals went quiet");
    expect(
      screen.getByRole("button", { name: actOf("Three deals went quiet") }),
    ).toHaveAccessibleDescription(/^Found, Weekly prospects routine/);
    expect(body.querySelector("[data-card-top]")).toBeNull();
    expect(within(body).queryByRole("heading")).toBeNull();
    const keys = ["Not now", "Dismiss", "Ask Atlas"];
    expect(keysOf(body).slice(-keys.length)).toEqual(keys);
    expect(within(body).queryByRole("button", { name: "More" })).toBeNull();
    expect(MAIN).toContain(within(body).getByRole("button", { name: "Ask Atlas" }).dataset.variant);
  });

  it("a stuck card", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "pilot-stuck",
      {
        title: "Atlas can't read the pilot thread",
        needs_you: true,
        stuck_reason: "Gmail stopped letting Atlas read the thread.",
        stuck_fix: "try_again",
      },
      { status: "failed", updated_at: AT },
    );
    await openMainWindow({ engine });

    const card = await shownCard("Atlas can't read the pilot thread");
    // Its kind word is left out once where it came from is named
    // (docs/adr/2026-11-06-cards-say-each-thing-once.md).
    expect(topLineOf(card)).not.toMatch(/^Retry/);
    inLayout(card, {
      top: "An app's change",
      title: "Atlas can't read the pilot thread",
      keys: ["Not now", "Stop", "Try again"],
    });
    expect(topLineOf(card)).not.toContain(CLOCK);
  });
});

describe("on Needs you", () => {
  it("a chat's question stays in its chat, never on Needs you", async () => {
    const engine = new FakeEngine();
    engine.tasks.set("job", job({ wait_reason: "answer", updated_at: AT }));
    engine.seed(
      "acme",
      [
        ["rep", "Renew Acme"],
        ["atlas", "One thing first."],
      ],
      "Acme renewal",
    );
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "q-1",
        questions: [
          {
            question: "Which contract version should the renewal follow?",
            options: ["Current", "Previous"],
            answer_kind: "choice" as const,
            presentation: "question",
          },
        ],
      });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    expect(await screen.findByRole("heading", { level: 1, name: /Needs you/ })).toBeInTheDocument();
    expect(
      screen.queryByRole("region", {
        name: cardOf("Which contract version should the renewal follow?"),
      }),
    ).toBeNull();
  });
});
