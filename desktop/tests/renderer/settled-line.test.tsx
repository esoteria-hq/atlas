// A settled card in a chat shrinks to its settled line: its icon and
// source, an outcome pill (green done, red failed, grey denied or put aside), a short detail, its
// follow-up keys, and a toggle that opens the whole card again, read-only. A card still going, or
// stuck with Try again, stays whole.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type {
  ApprovalCard,
  AskedQuestion,
  CardLifecycle,
  HistoryToolStep,
  SecureForm,
  TaskView,
} from "../../src/contract/generated";
import { engineOutcome, type Kept } from "./fake-card-outcome";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { moreItems, openMainWindow, cardOf } from "./open-main-window";
import { engineDoes, openFromRail, openSessionPage, sessionLog } from "./open-session";

const EMAIL: ApprovalCard = { ...structuredClone(PRICING_DRAFT), session_id: "compose-1" };

const HELD: ApprovalCard = {
  ...EMAIL,
  id: "card-linear",
  kind: "tool.action",
  account: "Northwind Linear",
  summary: "Make a Linear issue: Acme needs SSO before signing",
  heading: "Allow Atlas to create the Linear issue Acme needs SSO before signing?",
  body: {
    kind: "tool.action",
    tool_action: {
      app: "Linear",
      lines: [{ label: "Title", value: "Acme needs SSO before signing" }],
    },
  },
  yes_word: "Allow once",
  always_allow: true,
};

const TEXT: ApprovalCard = {
  ...EMAIL,
  id: "card-text",
  kind: "imessage.send",
  account: "Rowan's MacBook Pro",
  summary: "Text to Sam Ortiz",
  body: {
    kind: "imessage.send",
    text_message: {
      mac: "Rowan's MacBook Pro",
      to: "Sam Ortiz",
      group: false,
      people: ["+15551234567"],
      replying_to: null,
      text: "On my way",
    },
  },
  always_allow: true,
};

const RULE = "Updating opportunity stages in Salesforce";

const REVIEWED: ApprovalCard = {
  ...HELD,
  id: "card-reviewed",
  kind: "auto_review.action",
  account: "Salesforce",
  summary: "Move Acme to Negotiation",
  heading: "Allow Atlas to make changes in Salesforce?",
  body: {
    kind: "auto_review.action",
    auto_review: {
      reason: "Nobody asked to move Acme.",
      rule: RULE,
      review_failed: false,
      why_failed: null,
      app: "Salesforce",
      lines: [{ label: "Stage", value: "Negotiation" }],
    },
  },
};

async function settledInChat(card: ApprovalCard, settled: Partial<ApprovalCard>, kept?: Kept) {
  const engine = new FakeEngine();
  if (kept) engine.kept.set(card.id, kept);
  const { opened, region } = await settledIn(engine, card, settled);
  return { ...opened, engine, region, shown: within(region) };
}

function withSettled(card: ApprovalCard, settled: Partial<ApprovalCard>): ApprovalCard {
  const status = settled.status ?? card.status;
  const lifecycle =
    settled.lifecycle ?? (settled.status ? ({ status } as CardLifecycle) : card.lifecycle);
  return { ...structuredClone(card), ...settled, status, lifecycle };
}

async function settledIn(engine: FakeEngine, card: ApprovalCard, settled: Partial<ApprovalCard>) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Do it{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "act", {});
    run.toolComplete("call-1", "act", true, "Proposed.");
    run.proposeCard("call-1", { ...structuredClone(card), session_id: run.sessionId });
    run.complete("It waits for you.");
  });
  await screen.findByRole("region", { name: cardOf(card.summary) });
  await engineDoes(() => {
    const now = withSettled({ ...structuredClone(card), session_id: run.sessionId }, settled);
    engine.cards.set(card.id, now);
    engine.publish(run.sessionId, "approval.update", { card: structuredClone(now) });
  });
  return { opened, region: await screen.findByRole("region", { name: cardOf(card.summary) }) };
}

async function outcomeOf(shown: ReturnType<typeof within>) {
  await shown.findByRole("status");
  return outcomeNow(shown);
}

/**
 * Read now, for a `waitFor` to retry: a wait inside one keeps looking in a card that was drawn
 * anew.
 */
function outcomeNow(shown: ReturnType<typeof within>) {
  const said = shown.getByRole("status");
  const pill = said.querySelector("[data-tone]");
  return { pill: pill?.textContent, tone: pill?.getAttribute("data-tone"), said: said.textContent };
}

const EXPIRED: Kept = { drafts: null, ending: { kind: "expired", waited: 1800 } };
const CANCELLED: Kept = { drafts: null, ending: { kind: "new_message" } };
const SAVED: Kept = { drafts: { mailbox: "Gmail" }, ending: null };

describe("a settled approval card in a chat", () => {
  it.each([
    ["Allowed once", "success", HELD, { status: "sent" }],
    ["Allowed", "success", { ...HELD, always_allow: false, yes_word: "Allow" }, { status: "sent" }],
    [
      "Always allowed",
      "success",
      HELD,
      { status: "sent", lifecycle: { status: "sent", always_allowed: true } },
    ],
    [
      "Denied",
      "quiet",
      HELD,
      { status: "dismissed", lifecycle: { status: "dismissed", decided_by: "pressed" } },
    ],
    ["Expired", "quiet", HELD, { status: "dismissed" }, EXPIRED],
    ["Cancelled by your new message", "quiet", HELD, { status: "dismissed" }, CANCELLED],
    ["Sent", "success", EMAIL, { status: "sent" }],
    ["Sent", "success", TEXT, { status: "sent", allowed_recipient_outcome: "added" }],
    [
      "Didn't send",
      "failure",
      TEXT,
      {
        status: "failed",
        lifecycle: { status: "failed", stuck: false, problem: "Messages refused it." },
        allowed_recipient_outcome: "not_sent",
      },
    ],
    [
      "Dismissed",
      "quiet",
      EMAIL,
      { status: "dismissed", lifecycle: { status: "dismissed", decided_by: "pressed" } },
    ],
    [
      "Saved",
      "success",
      EMAIL,
      { status: "dismissed", lifecycle: { status: "dismissed", decided_by: "pressed" } },
      SAVED,
    ],
    [
      "Didn't send",
      "failure",
      EMAIL,
      {
        status: "failed",
        lifecycle: { status: "failed", stuck: false, problem: "Gmail refused it." },
      },
    ],
    [
      "Booked",
      "success",
      {
        ...HELD,
        kind: "calendar.change",
        body: {
          kind: "calendar.change",
          calendar: {
            action: "create",
            title: "Intro call",
            start: "2026-10-15T15:00:00+00:00",
            end: "2026-10-15T15:30:00+00:00",
            attendees: ["priya@acme.com"],
            location: "",
            description: "",
            response: null,
          },
        },
        yes_word: "Book",
      } as ApprovalCard,
      { status: "sent" },
    ],
  ] as const)("shrinks to %s (%s)", async (pill, tone, card, settled, kept?: Kept) => {
    const { engine, shown } = await settledInChat(card, settled, kept);

    const outcome = await outcomeOf(shown);
    expect(outcome.pill).toBe(pill);
    expect(outcome.tone).toBe(tone);
    expect(outcome.said).toContain(engine.outcome(card.id).detail);
    expect(shown.queryByRole("heading")).toBeNull();
  });

  it("a held card the user denies with a click shrinks to Denied, the engine keeping who decided", async () => {
    const engine = new FakeEngine();
    const held = { ...HELD, no_word: "Deny" };
    const opened = await openSessionPage(engine);
    await opened.user.type(opened.messageBox(), "Do it{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.proposeCard("call-1", { ...structuredClone(held), session_id: run.sessionId });
      run.complete("It waits for you.");
    });
    const card = await screen.findByRole("region", { name: cardOf(held.summary) });

    await opened.user.click(within(card).getByRole("button", { name: "Deny" }));

    const region = await screen.findByRole("region", { name: cardOf(held.summary) });
    expect((await outcomeOf(within(region))).pill).toBe("Denied");
    const decided = engine.cards.get(held.id);
    expect(decided?.lifecycle.status === "dismissed" ? decided.lifecycle.decided_by : null).toBe(
      "pressed",
    );
  });

  it.each([
    ["Sent", EMAIL, { status: "sent" }],
    [
      "Denied",
      HELD,
      { status: "dismissed", lifecycle: { status: "dismissed", decided_by: "pressed" } },
    ],
  ] as const)(
    "from an engine older than its outcome still shrinks to %s, worked out as it was",
    async (pill, card, settled) => {
      const engine = new FakeEngine();
      engine.sendsOutcome = false;
      const shown = within((await settledIn(engine, card, settled)).region);
      const sent = withSettled(card, settled);

      const outcome = await outcomeOf(shown);
      expect(outcome.pill).toBe(pill);
      expect(outcome.said).toContain(engineOutcome(sent).detail);
    },
  );

  it("names its icon's source on the line: the app a held action acts in, else its kind", async () => {
    expect((await settledInChat(HELD, { status: "sent" })).region).toHaveTextContent(/^Linear/);
  });

  it("the toggle opens the whole card read-only, and closes it again", async () => {
    const { user, shown } = await settledInChat(HELD, { status: "sent" });
    const toggle = shown.getByRole("button", { name: "Show the card" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    await user.click(toggle);
    expect(
      shown.getByRole("heading", HELD.heading !== undefined ? { name: HELD.heading } : undefined),
    ).toBeVisible();
    expect(shown.queryByRole("button", { name: "Allow once" })).toBeNull();
    expect(shown.queryByRole("button", { name: "Deny" })).toBeNull();

    await user.click(shown.getByRole("button", { name: "Hide the card" }));
    expect(shown.queryByRole("heading")).toBeNull();
  });

  it("keeps Open in its app on the line, a follow-up key with the card still shut", async () => {
    const link = "https://mail.google.com/mail/u/0/#all/thread-1";
    const { shown } = await settledInChat(EMAIL, {
      status: "sent",
      lifecycle: { status: "sent", link, link_app: "Gmail" },
    });

    expect(shown.getByRole("link", { name: "Open in Gmail" })).toHaveAttribute("href", link);
    expect(shown.queryByRole("heading")).toBeNull();
  });

  it.each([
    ["sending", { status: "sending" }],
    ["checking", { status: "unknown", lifecycle: { status: "unknown", checking: true } }],
  ] as const)("stays whole while %s", async (_state, settled) => {
    const { engine, shown } = await settledInChat(EMAIL, settled);
    expect(shown.getByRole("heading")).toBeVisible();
    const { word, why } = engine.outcome(EMAIL.id);
    expect(shown.getByText(why ?? word ?? "")).toBeVisible();
    expect(shown.queryByRole("button", { name: "Show the card" })).toBeNull();
  });

  it("opened once sent, shows no raw receipt id: Open in its app when it has a link", async () => {
    const link = "https://mail.google.com/mail/u/0/#all/thread-1";
    const { user, region, shown } = await settledInChat(EMAIL, {
      status: "sent",
      lifecycle: { status: "sent", link, link_app: "Gmail", result_id: "seeded-message" },
    });

    await user.click(shown.getByRole("button", { name: "Show the card" }));

    expect(region).not.toHaveTextContent("seeded-message");
    const body = shown.getByRole("heading").closest("[id]");
    expect(body).not.toBeNull();
    expect(
      within(body as HTMLElement).getByRole("link", { name: "Open in Gmail" }),
    ).toHaveAttribute("href", link);
  });

  it("opened once sent with no link, shows nothing in the receipt's place", async () => {
    const { user, region, shown } = await settledInChat(HELD, {
      status: "sent",
      lifecycle: { status: "sent", result_id: "seeded-message" },
    });

    await user.click(shown.getByRole("button", { name: "Show the card" }));

    expect(shown.getByRole("heading")).toBeVisible();
    expect(region).not.toHaveTextContent("seeded-message");
  });

  it("keeps its detail to one line, cut short with its whole words on hover", async () => {
    const { shown } = await settledInChat(HELD, { status: "sent" });

    const detail = shown.getByText(HELD.summary);
    expect(detail).toHaveClass("truncate");
    expect(detail).toHaveAttribute("title", HELD.summary);
  });

  it("an Auto Review card allowed once opens with no rule box: no rule was added", async () => {
    const { user, shown } = await settledInChat(REVIEWED, { status: "sent" });

    await user.click(shown.getByRole("button", { name: "Show the card" }));

    expect(
      shown.getByRole(
        "heading",
        REVIEWED.heading !== undefined ? { name: REVIEWED.heading } : undefined,
      ),
    ).toBeVisible();
    expect(shown.queryByRole("region", { name: cardOf(/Allow rules/) })).toBeNull();
  });

  it("an Auto Review card always allowed opens with the rule it added", async () => {
    const { user, shown } = await settledInChat(REVIEWED, {
      status: "sent",
      lifecycle: { status: "sent", always_allowed: true },
    });

    await user.click(shown.getByRole("button", { name: "Show the card" }));

    const box = shown.getByRole("region", { name: cardOf("Added to your Allow rules") });
    expect(box).toHaveTextContent(RULE);
    expect(shown.queryByRole("region", { name: cardOf("Adding to your Allow rules") })).toBeNull();
  });

  it("stays whole while stuck, with Try again", async () => {
    const { shown, region, user } = await settledInChat(EMAIL, {
      status: "failed",
      lifecycle: { status: "failed", stuck: true, problem: "Gmail refused it." },
    });
    expect(shown.getByRole("button", { name: /^(Connect|Reconnect) / })).toBeVisible();
    expect(await moreItems(user, region)).toEqual(["Try again"]);
    expect(shown.queryByRole("button", { name: "Show the card" })).toBeNull();
  });
});

describe("other settled cards in a chat", () => {
  it("a helper's question the user stopped shrinks to Dismissed", async () => {
    const engine = new FakeEngine();
    engine.tasks.set("parent", task("parent", null, "children"));
    engine.tasks.set("child", task("child", "parent", "answer"));
    engine.handlers["task.questions"] = (_params, { answer }) =>
      answer({
        question_id: "child:v1",
        questions: [
          {
            question: "Which contract version?",
            options: ["Current"],
            answer_kind: "choice",
            presentation: "question",
          },
        ],
      });
    engine.handlers["execution.attention"] = (_params, { answer }) =>
      answer({ accepted: true, until_at: null });
    engine.seed("acme", [["rep", "Draft the renewal"]], "Acme");
    const { user } = await openMainWindow({ engine });
    await openFromRail("Acme");
    await within(sessionLog()).findByText("Draft the renewal");
    const asks = within(
      await screen.findByRole("region", { name: cardOf("Which contract version?") }),
    );

    await user.click(asks.getByRole("button", { name: "Stop" }));

    const settled = () =>
      outcomeNow(within(screen.getByRole("region", { name: cardOf("Which contract version?") })));
    await waitFor(() => expect(settled().pill).toBe("Dismissed"));
    const outcome = settled();
    expect(outcome.tone).toBe("quiet");
    expect(outcome.said).toContain("Which contract version?");
  });

  it.each(["seeded", "quiet"] as const)(
    "a %s answered question stays in the reply that asked and opens to what was picked",
    async (mode) => {
      const engine = new FakeEngine();
      const question: AskedQuestion = {
        question: "Which list should I add these 40 leads to?",
        options: ["Q4 Outbound", "Enterprise renewals", "A new list"],
        answer_kind: "choice",
        presentation: "widget",
      };
      const questionId = "q1";
      engine.handlers["task.questions"] = (_params, { answer }) =>
        answer({ question_id: questionId, questions: [question] });
      if (mode === "seeded") {
        engine.tasks.set("t1", task("t1", null, "answer"));
        engine.seed(
          "acme",
          [
            ["rep", "Add the leads"],
            ["atlas", "Which list?", [ASKED(questionId), { kind: "text", text: "Which list?" }]],
          ],
          "Acme",
        );
      } else {
        engine.seed(
          "acme",
          [
            ["rep", "We need to update a list"],
            ["atlas", "Ready."],
          ],
          "Acme",
        );
      }
      const { user } = await openMainWindow({ engine });
      await openFromRail("Acme");
      if (mode === "quiet") {
        await user.type(
          screen.getByRole("textbox", { name: "Message Atlas" }),
          "Add the leads{Enter}",
        );
        const asking = await engine.nextRun();
        engine.tasks.set("t1", task("t1", null, "answer"));
        await engineDoes(() => {
          asking.send("Which list?");
          engine.publish(asking.sessionId, "questions.asked", {
            tool_call_id: questionId,
            questions: [question],
            blocking: true,
          });
          asking.complete();
          const stored = engine.stored.session(asking.sessionId).messages.at(-1);
          if (stored) stored.call_ids = [questionId];
        });
      }
      const asks = within(
        await screen.findByRole("region", {
          name: cardOf("Which list should I add these 40 leads to?"),
        }),
      );

      await user.click(asks.getByRole("button", { name: "Enterprise renewals" }));
      const run = await engine.nextRun();
      await engineDoes(() => run.complete("Added them to Enterprise renewals."));
      await within(sessionLog()).findByText("Added them to Enterprise renewals.");

      const card = await screen.findByRole("region", {
        name: cardOf("Which list should I add these 40 leads to?"),
      });
      const shown = within(card);
      const outcome = await outcomeOf(shown);
      expect(outcome.pill).toBe("Answered");
      expect(outcome.tone).toBe("success");
      expect(outcome.said).toContain("Enterprise renewals");
      const asked = within(sessionLog()).getByText("Which list?").closest("article") as HTMLElement;
      expect(asked).toContainElement(card);
      await user.click(shown.getByRole("button", { name: "Show the card" }));
      expect(shown.getByRole("button", { name: "Enterprise renewals" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      expect(shown.getByRole("button", { name: "Q4 Outbound" })).toBeDisabled();

      cleanup();
      await openMainWindow({ engine });
      await openFromRail("Acme");
      await within(sessionLog()).findByText("Added them to Enterprise renewals.");
      const again = await screen.findByRole("region", {
        name: cardOf("Which list should I add these 40 leads to?"),
      });
      const reloaded = await outcomeOf(within(again));
      expect(reloaded.pill).toBe("Answered");
      expect(reloaded.said).toContain("Enterprise renewals");
      const askedAgain = within(sessionLog()).getByText("Which list?").closest("article");
      expect(askedAgain).toContainElement(again);
    },
  );

  it.each([
    ["Filled", "success", LOGIN, "Sign in to Acme · Used once, not saved."],
    ["Submitted", "success", CODE, "Enter your Acme code"],
  ] as const)("a Secure Form shrinks to %s", async (pill, tone, asked, detail) => {
    const engine = new FakeEngine();
    const opened = await openSessionPage(engine);
    await opened.user.type(opened.messageBox(), "Sign in to Acme for me{Enter}");
    const run = await engine.nextRun();
    const form = asked(run.sessionId);
    await engineDoes(() => {
      run.toolStart("call-1", "request_user_form", {});
      run.toolComplete("call-1", "request_user_form", true, "Asked you.");
      engine.secureForms.ask(form);
      run.complete("");
    });
    const card = within(await screen.findByRole("region", { name: cardOf(form.reason) }));
    await opened.user.click(card.getByRole("button", { name: "Open" }));
    const panel = within(await screen.findByRole("dialog", { name: form.reason }));
    for (const field of form.fields)
      await opened.user.type(panel.getByLabelText(field.label), "123456");
    await opened.user.click(panel.getByRole("button", { name: "Submit" }));

    const outcome = await waitFor(() =>
      outcomeNow(within(screen.getByRole("region", { name: cardOf(form.reason) }))),
    );
    expect(outcome.pill).toBe(pill);
    expect(outcome.tone).toBe(tone);
    expect(outcome.said).toContain(detail);
    const shown = within(screen.getByRole("region", { name: cardOf(form.reason) }));
    expect(shown.getByText("app.acme-widgets.example")).toBeVisible();
    expect(shown.queryByRole("textbox")).toBeNull();
  });

  it("a Secure Form the user cancelled shrinks to Cancelled", async () => {
    const engine = new FakeEngine();
    const opened = await openSessionPage(engine);
    await opened.user.type(opened.messageBox(), "Sign in to Acme for me{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.toolStart("call-1", "request_user_form", {});
      run.toolComplete("call-1", "request_user_form", true, "Asked you.");
      engine.secureForms.ask(LOGIN(run.sessionId));
      run.complete("");
    });
    await screen.findByRole("region", { name: cardOf("Sign in to Acme") });

    await engineDoes(() => engine.secureForms.decline("form-1"));

    const outcome = await waitFor(() =>
      outcomeNow(within(screen.getByRole("region", { name: cardOf("Sign in to Acme") }))),
    );
    expect(outcome.pill).toBe("Cancelled");
    expect(outcome.tone).toBe("quiet");
    expect(outcome.said).toContain("Sign in to Acme");
  });
});

const ASKED = (callId: string): HistoryToolStep => ({
  kind: "tool",
  tool_call_id: callId,
  name: "ask_user",
  arguments: {},
  doing: "Asking you",
  did: "Asked you",
  ok: true,
  summary: "",
});

function task(id: string, parent: string | null, wait: TaskView["wait_reason"]): TaskView {
  return {
    steps: [],
    id,
    session_id: "acme",
    instruction: parent ? "Compare renewal dates" : "Draft the renewal",
    parent_id: parent,
    status: "waiting",
    wait_reason: wait,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  };
}

const LOGIN = (sessionId: string): Omit<SecureForm, "state" | "asked_at"> => ({
  id: "form-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  task_id: "task-1",
  origin: "https://app.acme-widgets.example",
  reason: "Sign in to Acme",
  fields: [
    { id: "username", label: "Email", kind: "username", secret: false },
    { id: "password", label: "Password", kind: "password", secret: true },
  ],
  login: true,
  submit_after_fill: false,
  code_only: false,
});

const CODE = (sessionId: string): Omit<SecureForm, "state" | "asked_at"> => ({
  ...LOGIN(sessionId),
  reason: "Enter your Acme code",
  fields: [{ id: "code", label: "Code", kind: "otp", secret: true }],
  login: false,
  submit_after_fill: true,
  code_only: true,
});
