// One card format in a chat and on Home and Approvals (`.scratch/card-parity/issues/16-home-and-chat.md`,
// the design page's "Home and chat", the user 2026-11-02: "not pixel-identical, generally the same
// format"): each kind that can be in both places shows the same top line (its app alone, no time),
// title (said once, no summary under it), keys and main key with its book's dot; outside a chat it adds only where it came from (its about line)
// and Not now, and a chat has neither.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, SecureForm, TaskView, Worth } from "../../src/contract/generated";
import { routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { EMAILS_QUOTE } from "./fake-quotes";
import userEvent from "@testing-library/user-event";
import { moreItems, openMainWindow, railTo, shownCard, cardOf } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, openSessionPage, sessionLog } from "./open-session";

const ROUTINE = "Weekly prospects";
/** When the work asked, in this computer's zone, and its top line's words for it. */
const ASKED_AT = new Date(2026, 10, 2, 14, 14).getTime() / 1000;
const ASKED_CLOCK = "2:14 pm";

/** A card's top line: its words before its title. */
const topLineOf = (card: HTMLElement) => {
  const text = card.textContent ?? "";
  return text.slice(0, text.indexOf(within(card).getAllByRole("heading")[0]?.textContent ?? ""));
};
const FROM = `${ROUTINE} routine`;

const GROW: Worth = {
  deal_id: "deal-acme",
  amount_cents: 2_250_000,
  currency: "USD",
  book: "grow",
  basis: "Acme pilot",
  how: "Acme's open deal, $22,500 at Proposal",
  source: "HubSpot deal 18273645",
  by: "atlas",
};

const BASE: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "tool.action",
  account: "rowan@example.com",
  summary: "",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  crm: null,
  note: null,
  text_message: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  value: GROW,
  proposed_at: Date.UTC(2026, 10, 2, 14, 14) / 1000,
  click_only: false,
  yes_word: "Allow once",
  no_word: "Deny",
  place: "approvals",
  category: "answer",
};

/** A kind as the engine sends it, and what its card shows in either place. */
interface Kind {
  card: ApprovalCard;
  /** The top line: the app's name alone. */
  top: string;
  /** The title, when it isn't Atlas's heading (a purchase's "item · amount"). */
  title?: string;
  /** The main key's words. */
  yes: string;
}

const kind = (
  overrides: Partial<ApprovalCard> & Pick<ApprovalCard, "kind" | "summary">,
  shown: Omit<Kind, "card">,
): Kind => ({ card: { ...BASE, ...overrides }, ...shown });

const KINDS: Record<string, Kind> = {
  email: kind(
    {
      kind: "email.send",
      summary: "Email to dana@acme.com: Following up on the pilot",
      heading: "Following up on the pilot",
      email: {
        to: ["dana@acme.com"],
        cc: [],
        bcc: [],
        subject: "Following up on the pilot",
        body: "Hi Dana, here's the pricing for a 20-seat pilot.",
        thread_id: null,
        attached: [],
        replying_to: null,
      },
      yes_word: "Send",
      no_word: "Dismiss",
    },
    { top: "Email", yes: "Send" },
  ),
  Slack: kind(
    {
      kind: "slack.send",
      summary: "Slack message to #acme-deal in Esoteria",
      heading: "Thursday works for the pilot review",
      slack: {
        workspace: "Esoteria",
        workspace_address: "esoteria.slack.com",
        destination: {
          channel_id: "C0ACME",
          label: "#acme-deal",
          kind: "channel",
          shared: false,
          members: 6,
        },
        thread: null,
        text: "Thursday works for the pilot review.",
        markup: "Thursday works for the pilot review.",
        warnings: [],
      },
      yes_word: "Send",
      no_word: "Dismiss",
    },
    { top: "Slack", yes: "Send" },
  ),
  text: kind(
    {
      kind: "imessage.send",
      summary: "Text to Sam Ortiz",
      heading: "Text Sam the pricing",
      text_message: {
        mac: "Rowan's MacBook Pro",
        to: "Sam Ortiz",
        group: false,
        people: ["+15551234567"],
        replying_to: null,
        text: "Sending the pricing now.",
      },
      yes_word: "Send",
      no_word: "Dismiss",
    },
    { top: "Messages", yes: "Send" },
  ),
  calendar: kind(
    {
      kind: "calendar.change",
      summary: "Book Acme pricing",
      heading: "Acme pricing",
      calendar: {
        action: "create",
        title: "Acme pricing",
        start: "2026-11-04T15:00:00Z",
        end: "2026-11-04T15:30:00Z",
        attendees: ["dana@acme.com"],
        location: "",
        description: "",
        response: null,
      },
      yes_word: "Book",
      no_word: "Dismiss",
    },
    { top: "Calendar", yes: "Book" },
  ),
  "website send": kind(
    {
      kind: "browser.send",
      summary: "InMail to Rosa",
      heading: "Message Rosa on LinkedIn",
      browser: {
        url: "https://www.linkedin.com/messaging",
        site: "LinkedIn",
        title: "Message Rosa",
        button: "Send",
        fields: [{ label: "Message", value: "Hi Rosa", one_line: false }],
      },
      yes_word: "Send",
      no_word: "Dismiss",
    },
    { top: "LinkedIn", yes: "Send" },
  ),
  CRM: kind(
    {
      kind: "crm.change",
      summary: "Move the Acme opportunity from Proposal to Negotiation",
      heading: "Allow Atlas to update Acme pilot in HubSpot?",
      crm: {
        crm: "HubSpot",
        kind: "deal",
        record: "deal Acme pilot",
        name: "Acme pilot",
        changes: [{ field: "stage", label: "Stage", old: "Proposal", new: "Negotiation" }],
        note: null,
        stages: [],
      },
      always_allow: true,
    },
    { top: "HubSpot", yes: "Allow once" },
  ),
  notes: kind(
    {
      kind: "notes.append",
      summary: "Add to the Acme call note",
      heading: "Allow Atlas to add to your Acme call note?",
      note: {
        mac: "Rowan's MacBook Pro",
        title: "Acme call",
        folder: "Deals",
        account: "iCloud",
        shared: true,
        text: "Next: send pricing by Friday.",
      },
      yes_word: "Add to note",
    },
    { top: "Notes", yes: "Add to note" },
  ),
  "tool action": kind(
    {
      kind: "tool.action",
      summary: "Make a Linear issue: Acme needs SSO before signing",
      heading: "Allow Atlas to create the Linear issue Acme needs SSO before signing?",
      tool_action: {
        app: "Linear",
        lines: [{ label: "Title", value: "Acme needs SSO before signing" }],
      },
      always_allow: true,
    },
    { top: "Linear", yes: "Allow once" },
  ),
  "Auto Review": kind(
    {
      kind: "auto_review.action",
      summary: "Move the Acme opportunity from Proposal to Negotiation",
      heading: "Allow Atlas to make changes in Salesforce?",
      auto_review: {
        reason: "Nobody asked to move this deal.",
        rule: "Updating opportunity stages in Salesforce",
        review_failed: false,
        app: "Salesforce",
        lines: [{ label: "Stage", value: "Negotiation" }],
      },
      always_allow: true,
    },
    { top: "Salesforce", yes: "Allow once" },
  ),
  "Google request": kind(
    {
      kind: "google.request",
      summary: "Share the Acme pilot plan with dana@acme.com",
      heading: "Allow Atlas to make changes in Google?",
      request: {
        app: "Google",
        method_id: "drive.permissions.create",
        http_method: "POST",
        url: "https://www.googleapis.com/drive/v3/files/f-1/permissions",
        body: '{"role": "writer"}',
      },
      yes_word: "Allow",
    },
    { top: "Google", yes: "Allow" },
  ),
  "Microsoft request": kind(
    {
      kind: "microsoft.request",
      summary: "Share the Acme pilot plan with dana@acme.com",
      heading: "Allow Atlas to make changes in Microsoft?",
      request: {
        app: "Microsoft",
        method_id: "drive.permissions.create",
        http_method: "POST",
        url: "https://graph.microsoft.com/v1.0/me/drive/items/f-1/invite",
        body: '{"roles": ["write"]}',
      },
      yes_word: "Allow",
    },
    { top: "Microsoft", yes: "Allow" },
  ),
  launch: kind(
    {
      kind: "app.launch",
      summary: "Run Start-Sequence in Hunter",
      heading: "Allow Atlas to start the Hunter sequence?",
      app_launch: {
        app: "Hunter",
        action: "Start-Sequence",
        called: "sequence",
        campaign: "42",
        people: null,
        runs_on: [{ name: "id", value: "42" }],
        outcome: null,
      },
      click_only: true,
      yes_word: "Launch",
      no_word: "Dismiss",
    },
    { top: "Hunter", yes: "Launch" },
  ),
  credits: kind(
    {
      kind: "credits.spend",
      summary: "Get emails from Apollo for Sustainability heads",
      heading: "Allow Atlas to spend 200 Apollo credits?",
      spend: {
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
      },
      click_only: true,
      yes_word: "Spend credits",
      no_word: "Dismiss",
    },
    { top: "Apollo", yes: "Spend credits" },
  ),
  purchase: kind(
    {
      kind: "finance.buy",
      summary: "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00",
      heading: "Allow Atlas to buy a SaaStr Annual 2027 ticket?",
      purchase: {
        provider: "ramp",
        app: "Ramp",
        item: "SaaStr Annual 2027 ticket",
        merchant: "SaaStr",
        site: "https://saastr.example",
        amount: { amount_minor: 39900, currency: "USD", display: "$399.00" },
        lines: [{ label: "1 x SaaStr Annual 2027 ticket", value: "$399.00" }],
        card: "Ramp Agent Card (Software)",
        pay_with: ["Ramp Agent Card (Software)"],
        status: null,
        test: false,
        outcome: null,
        confirmation: null,
      },
      click_only: true,
      yes_word: "Buy",
      yes_key: "Buy $399.00",
      no_word: "Dismiss",
    },
    // Its title says what and how much: "{purchase} · {amount}".
    { top: "Ramp", title: "SaaStr Annual 2027 ticket · $399.00", yes: "Buy $399.00" },
  ),
  quote: kind(
    {
      kind: "sales.quote",
      account: "Atlas",
      summary: "Find work emails, up to 25",
      heading: "Allow Atlas to find 25 work emails?",
      quote: EMAILS_QUOTE,
      click_only: true,
      yes_word: "Pay and start",
      no_word: "Dismiss",
    },
    { top: "Atlas", yes: "Pay and start" },
  ),
  "rule change": kind(
    {
      kind: "rule.change",
      summary: "Add an Allow rule: Updating opportunity stages in Salesforce",
      heading: "Add rule?",
      rule: {
        action: "add",
        text: "Updating opportunity stages in Salesforce",
        kind: "allow_automatically",
        before: null,
      },
      click_only: true,
      yes_word: "Add rule",
      // An "Add rule?" card's no is Not now (the engine's `held_policies.RULE`).
      no_word: "Not now",
    },
    { top: "Auto Review", yes: "Add rule" },
  ),
};

/** Every key on the card, in order, by its words; Details is a fold, not a key, and Close card
 * (off a chat) closes the card to its row, deciding nothing. */
const keysOf = (card: HTMLElement) =>
  within(card)
    .getAllByRole("button")
    .map((key) => key.getAttribute("aria-label") ?? key.textContent)
    .filter((words) => words !== "Details" && words !== "Close card");

/** `card` raised in a chat, as the engine places it: no about line there. */
async function inChat(card: ApprovalCard, engine = new FakeEngine()) {
  const page = await openMainWindow({ engine });
  await page.user.type(messageBox(), "Take care of Acme{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", {
      ...structuredClone(card),
      place: "chat",
      about: null,
      session_id: run.sessionId,
    });
    run.complete("It waits for you.");
  });
  return screen.findByRole("region", { name: cardOf(card.summary) });
}

/** `card` from the user's routine, waiting on Needs you. */
async function onApprovals(card: ApprovalCard) {
  const engine = new FakeEngine();
  engine.cards.set(card.id, {
    ...structuredClone(card),
    place: "approvals",
    about: { routine: ROUTINE, item: null },
  });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  return screen.findByRole("region", { name: cardOf(card.summary) });
}

/** What both places must agree on. */
function shownOf(card: HTMLElement, { top, yes }: Omit<Kind, "card">) {
  const shown = within(card);
  return {
    // The top line leads the card.
    top: shown.getAllByText(top, { exact: true })[0]?.textContent,
    title: shown.getByRole("heading").textContent,
    yes: shown.getByRole("button", { name: yes }).getAttribute("data-variant"),
  };
}

describe.each(Object.entries(KINDS))("the %s card", (_, kindOf) => {
  const { card, ...shown } = kindOf;

  it("reads the same in a chat and on Approvals, which adds only its about line and Not now", async () => {
    const chat = await inChat(card);
    const chatShown = shownOf(chat, shown);
    const chatKeys = keysOf(chat);
    // A card whose own no is Not now (an "Add rule?" card) shows it in both places, and gets no
    // second one off a chat.
    const ownNotNow = card.no_word === "Not now";
    expect(within(chat).queryByText(FROM)).toBeNull();
    expect(chatKeys.filter((words) => words === "Not now")).toHaveLength(ownNotNow ? 1 : 0);
    // The title is said once: no summary under it.
    expect(within(chat).queryByText(card.summary)).toBeNull();
    // No time on its top line.
    expect(topLineOf(chat)).not.toMatch(/\d:\d\d [ap]m/);
    cleanup();

    const approvals = await onApprovals(card);
    // Off a chat a card keeps three keys and the rest behind More (FIX-SPEC-R5 R4): the keys and
    // what More holds are the chat's keys.
    const more = approvals.querySelector('button[aria-label="More"]')
      ? await moreItems(userEvent.setup(), approvals)
      : [];
    const approvalsKeys = keysOf(approvals).filter((words) => words !== "More");

    expect(shownOf(approvals, shown)).toEqual(chatShown);
    expect(chatShown.yes).toBe("yes");
    expect(chatShown.title).toBe(shown.title ?? card.heading);
    expect(within(approvals).getByText(FROM)).toBeVisible();
    // Send it myself is offered only in the chat the card is in, where the Screen is.
    expect([...approvalsKeys.filter((words) => words !== "Not now"), ...more].sort()).toEqual(
      chatKeys.filter((words) => words !== "Send it myself" && words !== "Not now").sort(),
    );
    expect(approvalsKeys.filter((words) => words === "Not now")).toHaveLength(1);
    expect(approvalsKeys.at(-1)).toBe(shown.yes);
  });
});

describe("a stuck approval card", () => {
  const stuck = (card: ApprovalCard): ApprovalCard => ({
    ...card,
    status: "failed",
    stuck: true,
    problem: "Gmail refused it.",
  });
  const email = KINDS.email?.card ?? BASE;
  /** The user's mailbox is still connected: Gmail's refusal, not a lost sign-in, stopped it. */
  const connected = () => {
    const engine = new FakeEngine();
    engine.connect("rowan@example.com");
    return engine;
  };

  it("names its app on its top line, as it did while it waited", async () => {
    const card = await inChat(stuck(email), connected());

    expect(topLineOf(card)).toMatch(/^Email/);
    expect(topLineOf(card)).not.toMatch(/Paused/);
    expect(keysOf(card).slice(-2)).toEqual(["Discard", "Try again"]);
    expect(keysOf(card)).not.toContain("Not now");
  });

  it("on Approvals has Not now first, which sets it aside until the morning", async () => {
    const engine = connected();
    engine.cards.set(email.id, { ...stuck(email), place: "approvals" });
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: cardOf(email.summary) });

    expect(topLineOf(card)).toMatch(/^Email/);
    expect(keysOf(card).slice(-3)).toEqual(["Not now", "Discard", "Try again"]);
    await page.user.click(within(card).getByRole("button", { name: "Not now" }));

    expect(engine.decisions.at(-1)).toMatchObject({ decision: "not_now" });
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: cardOf(email.summary) })).toBeNull(),
    );
  });
});

describe("an email draft's title", () => {
  const email = KINDS.email?.card ?? BASE;

  it("is Atlas's heading, never its subject, in a chat and on Approvals", async () => {
    const draft = { ...email, heading: "Email dana@acme.com" };

    const chat = await inChat(draft);
    expect(within(chat).getByRole("heading")).toHaveTextContent("Email dana@acme.com");
    // Its subject is a field.
    expect(within(chat).getByRole("textbox", { name: "Subject" })).toHaveValue(
      "Following up on the pilot",
    );
    cleanup();
    const approvals = await onApprovals(draft);
    expect(within(approvals).getByRole("heading")).toHaveTextContent("Email dana@acme.com");
  });

  it("is Atlas's heading when the draft has no subject yet", async () => {
    const draft = {
      ...email,
      heading: "Email dana@acme.com",
      email: email.email ? { ...email.email, subject: "" } : null,
    };

    expect(within(await inChat(draft)).getByRole("heading")).toHaveTextContent(
      "Email dana@acme.com",
    );
  });
});

/** A task waiting on the user, in the chat "acme" or as a piece of Atlas's work. */
const waitingTask = (overrides: Partial<TaskView>): TaskView => ({
  steps: [],
  id: "job",
  session_id: "acme",
  instruction: "Follow up with Rosa",
  parent_id: null,
  status: "waiting",
  wait_reason: "answer",
  result: "",
  stop_requested: false,
  iterations: 1,
  spent_usd: 0,
  reserved_usd: 0,
  created_at: 1,
  updated_at: 2,
  ...overrides,
});

/** The chat "acme", open, with `task` waiting in it. */
async function chatWaiting(engine: FakeEngine, task: TaskView) {
  engine.tasks.set(task.id, task);
  engine.seed(
    "acme",
    [
      ["rep", "Follow up with Rosa"],
      ["atlas", "One thing first."],
    ],
    "Acme",
  );
  await openMainWindow({ engine });
  await openFromRail("Acme");
  await within(sessionLog()).findByText("One thing first.");
}

/** Needs you, with `task` waiting as the user's routine's work. */
async function workWaiting(engine: FakeEngine, task: TaskView, forms: SecureForm[] = []) {
  routineRun(
    engine,
    task.id,
    ROUTINE,
    { title: "Follow up with Rosa", needs_you: true, secure_forms: forms },
    task,
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
}

/** The keys a card of Atlas's asks shows, by their words: none of a question's options. */
const asksKeysOf = (card: HTMLElement) => {
  const options = within(card).queryByRole("group");
  return within(card)
    .getAllByRole("button")
    .filter((key) => !options?.contains(key) && key.getAttribute("aria-label") !== "Close card")
    .map((key) => key.textContent);
};

const QUESTION = {
  question: "Which lists should Rosa's follow-up go to?",
  options: ["Q4 Outbound", "Enterprise renewals"],
  answer_kind: "choice" as const,
  multi_select: true,
  presentation: "question" as const,
};

const asks = (engine: FakeEngine) => {
  engine.handlers["task.questions"] = (_params, { answer }) =>
    answer({ question_id: "q-1", questions: [QUESTION] });
};

describe("a question card", () => {
  // In a chat the question is the card: no top line (the user, 2026-11-06).
  it("in a chat: no top line, the question, a quiet Skip and Done", async () => {
    const engine = new FakeEngine();
    asks(engine);
    await chatWaiting(engine, waitingTask({ updated_at: ASKED_AT }));

    const card = await screen.findByRole("region", { name: cardOf(QUESTION.question) });
    expect(within(card).queryByText("Question")).toBeNull();
    expect(within(card).queryByText(ASKED_CLOCK)).toBeNull();
    expect(within(card).getByRole("heading")).toHaveTextContent(QUESTION.question);
    expect(within(card).queryByText(FROM)).toBeNull();
    expect(asksKeysOf(card)).toEqual(["Skip", "Done"]);
    expect(within(card).getByRole("button", { name: "Done" })).toHaveAttribute(
      "data-variant",
      "primary",
    );
  });

  it("on Approvals: the same, with its about line and Not now", async () => {
    const engine = new FakeEngine();
    asks(engine);
    await workWaiting(engine, waitingTask({ session_id: "job-job", updated_at: ASKED_AT }));

    const card = await shownCard(QUESTION.question);
    // Its top line names where it came from, never "Question" once that is named
    // (docs/adr/2026-11-06-cards-say-each-thing-once.md); Stop says what its decline does there:
    // Atlas stops that work (the user, 2026-11-06).
    expect(topLineOf(card)).not.toContain("Question");
    expect(topLineOf(card)).not.toContain(ASKED_CLOCK);
    expect(within(card).getByRole("heading")).toHaveTextContent(QUESTION.question);
    expect(within(card).getByText(FROM)).toBeVisible();
    expect(asksKeysOf(card)).toEqual(["Not now", "Stop", "Done"]);
    expect(within(card).getByRole("button", { name: "Done" })).toHaveAttribute(
      "data-variant",
      "primary",
    );
  });
});

const UNSURE = waitingTask({
  wait_reason: "reconciliation",
  steps: [
    {
      call_id: "send",
      name: "browser_click",
      doing: "Sending Rosa the follow-up",
      did: "Sent Rosa the follow-up",
      status: "uncertain",
      summary: "",
    },
  ],
});

describe("a did-it-go-through card", () => {
  const heading = "Did this go through: Sending Rosa the follow-up?";

  it("in a chat: Question on its top line, what it asks, and Answer", async () => {
    await chatWaiting(new FakeEngine(), { ...UNSURE, updated_at: ASKED_AT });

    const card = await screen.findByRole("region", { name: cardOf("Did this go through?") });
    expect(within(card).getByText("Question")).toBeVisible();
    expect(topLineOf(card)).not.toContain(ASKED_CLOCK);
    expect(within(card).getByRole("heading")).toHaveTextContent(heading);
    expect(within(card).queryByText(FROM)).toBeNull();
    expect(asksKeysOf(card)).toEqual(["Answer"]);
  });

  it("on Approvals: the same, with its about line and Not now, which sets its work aside", async () => {
    const engine = new FakeEngine();
    await workWaiting(engine, { ...UNSURE, session_id: "job-job", updated_at: ASKED_AT });

    const card = await shownCard("Did this go through?");
    // Its about line names where it came from, so its top line leaves out "Question".
    expect(within(card).queryByText("Question")).toBeNull();
    expect(topLineOf(card)).not.toContain(ASKED_CLOCK);
    expect(within(card).getByRole("heading")).toHaveTextContent(heading);
    expect(within(card).getByText(FROM)).toBeVisible();
    expect(asksKeysOf(card)).toEqual(["Not now", "Answer"]);

    await engineDoes(() => within(card).getByRole("button", { name: "Not now" }).click());
    expect(engine.requests.find((r) => r.method === "execution.attention")?.params).toEqual({
      task_id: "job",
      action: "not_now",
    });
  });
});

const LOGIN = (sessionId: string): SecureForm => ({
  id: "form-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  task_id: "job",
  origin: "https://app.acme-widgets.example",
  reason: "Sign in to Acme",
  fields: [
    { id: "username", label: "Email", kind: "username", secret: false },
    { id: "password", label: "Password", kind: "password", secret: true },
  ],
  login: true,
  submit_after_fill: false,
  code_only: false,
  state: "waiting",
  asked_at: 1_800_000_000,
});

describe("a Secure Form row", () => {
  it("in a chat: its title, Opens a secure form, and Open", async () => {
    const engine = new FakeEngine();
    const { user } = await openSessionPage(engine);
    await user.type(messageBox(), "Sign in to Acme for me{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.toolStart("call-1", "request_user_form", {});
      run.toolComplete("call-1", "request_user_form", true, "Asked you to fill in a Secure Form.");
      engine.secureForms.ask(LOGIN(run.sessionId));
      run.complete("");
    });

    const row = await screen.findByRole("region", { name: cardOf("Sign in to Acme") });
    expect(within(row).getByText("Opens a secure form")).toBeVisible();
    expect(keysOf(row)).toEqual(["Open"]);
    // Black, like every card's main key.
    expect(within(row).getByRole("button", { name: "Open" })).toHaveAttribute(
      "data-variant",
      "primary",
    );
  });

  it("on Approvals: the same, after its about line, with Not now, which sets its work aside, and Stop", async () => {
    const engine = new FakeEngine();
    const form = LOGIN("job-job");
    engine.secureForms.forms.push(structuredClone(form));
    await workWaiting(engine, waitingTask({ session_id: "job-job" }), [form]);

    const row = await screen.findByRole("region", { name: cardOf("Sign in to Acme") });
    expect(within(row).getByText(`${FROM} · Opens a secure form`)).toBeVisible();
    expect(keysOf(row)).toEqual(["Not now", "Stop", "Open"]);

    await engineDoes(() => within(row).getByRole("button", { name: "Not now" }).click());
    expect(engine.requests.find((r) => r.method === "execution.attention")?.params).toEqual({
      task_id: "job",
      action: "not_now",
    });
  });
});
