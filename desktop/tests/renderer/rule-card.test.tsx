// The "Add rule?" card in the chat (ProposeRuleChange).
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo, cardOf } from "./open-main-window";
import { engineDoes, openSessionPage, openSettled } from "./open-session";

const SENTENCE = "Send my follow-up emails without asking";

const ADD_RULE: ApprovalCard = {
  id: "card-rule",
  session_id: "session-1",
  kind: "rule.change",
  account: "Atlas",
  summary: `Add rule to Allow automatically: "${SENTENCE}"`,
  heading: "Add rule?",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: {
    kind: "rule.change",
    rule: { action: "add", text: SENTENCE, kind: "allow_automatically", before: null },
  },
  proposed_at: 1_791_558_000,
  click_only: true,
  yes_word: "Add rule",
  place: "approvals",
  category: "answer",
};

const card = () => screen.getByRole("region", { name: cardOf(ADD_RULE.summary) });

async function proposed(engine: FakeEngine, shown: ApprovalCard = ADD_RULE) {
  const opened = await openSessionPage(engine);
  await opened.user.type(
    opened.messageBox(),
    "From now on send my follow-ups without asking{Enter}",
  );
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "rule_propose", {});
    run.toolComplete("call-1", "rule_propose", true, "Proposed: the card is the whole ask.");
    run.proposeCard("call-1", { ...shown, session_id: run.sessionId });
    run.complete("");
  });
  return { ...opened, run };
}

describe("the Add rule? card", () => {
  it("shows the exact sentence and its list", async () => {
    await proposed(new FakeEngine());

    expect(within(card()).getByRole("heading", { name: "Add rule?" })).toBeInTheDocument();
    expect(within(card()).getByText(SENTENCE)).toBeInTheDocument();
    expect(card()).toHaveTextContent("List Allow automatically");
    expect(within(card()).queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  });

  it("Add rule sends the user's press", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine);

    await user.click(within(card()).getByRole("button", { name: "Add rule" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([
        { approval_id: "card-rule", decision: "approve", by: "pressed" },
      ]),
    );
  });

  it("Not now, the engine's no word, dismisses it; no second Not now sets it aside", async () => {
    const engine = new FakeEngine();
    const { user } = await proposed(engine, {
      ...ADD_RULE,
      no_word: "Not now",
      place: "approvals",
    });

    expect(within(card()).getAllByRole("button", { name: "Not now" })).toHaveLength(1);
    await user.click(within(card()).getByRole("button", { name: "Not now" }));

    await waitFor(() =>
      expect(engine.decisions).toMatchObject([{ approval_id: "card-rule", decision: "dismiss" }]),
    );
  });

  it("once added, its pill says the Add rule pressed gone through and where the rule now is", async () => {
    const engine = new FakeEngine();
    const { run } = await proposed(engine);

    await engineDoes(() =>
      engine.publish(run.sessionId, "approval.update", {
        card: {
          ...ADD_RULE,
          session_id: run.sessionId,
          status: "sent",
          lifecycle: { status: "sent", decided_at: 1_791_558_060 },
        },
      }),
    );
    expect(within(card()).getByRole("status")).toHaveTextContent("Added rule");
    await openSettled(card());

    expect(card()).toHaveTextContent(
      "Added to Allow automatically. It's in Settings → Auto-review.",
    );
  });

  it("an update shows the rule as it stands beside the new sentence", async () => {
    const changed = "Send my follow-up emails to customers without asking";
    await proposed(new FakeEngine(), {
      ...ADD_RULE,
      heading: "Update rule?",
      yes_word: "Update rule",
      body: {
        kind: "rule.change",
        rule: {
          action: "update",
          text: changed,
          kind: "allow_automatically",
          before: { text: SENTENCE, kind: "allow_automatically" },
        },
      },
    });

    expect(card()).toHaveTextContent(`Now ${SENTENCE}`);
    expect(within(card()).getByText(changed)).toBeInTheDocument();
    expect(within(card()).getByRole("button", { name: "Update rule" })).toBeInTheDocument();
  });
});

describe("Settings → Auto-review after an Add rule? card", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 29, 9, 30));
  });
  afterEach(() => vi.useRealTimers());

  it("reads the rules again once the card went, showing the new rule", async () => {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
    await settingsTo(page.user, "Auto-review");
    const section = await screen.findByRole("region", { name: cardOf("Auto-review") });
    await within(section).findByText("No rules yet.");

    engine.autoReview.seed(SENTENCE, "allow_automatically", "chat");
    await engineDoes(() =>
      engine.publish("session-1", "approval.update", {
        card: { ...ADD_RULE, status: "sent", lifecycle: { status: "sent" } },
      }),
    );

    const rules = await within(section).findByRole("table", { name: "Your rules" });
    expect(rules).toHaveTextContent(SENTENCE);
  });
});

describe("Settings → Auto-review after Always allow next time", () => {
  it("reads the rules again once an expired card saved its rule", async () => {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
    await settingsTo(page.user, "Auto-review");
    const section = await screen.findByRole("region", { name: cardOf("Auto-review") });
    await within(section).findByText("No rules yet.");

    engine.autoReview.seed(SENTENCE, "allow_automatically", "card");
    await engineDoes(() =>
      engine.publish("session-1", "approval.update", {
        card: {
          ...ADD_RULE,
          kind: "auto_review.action",
          body: {
            kind: "auto_review.action",
            auto_review: {
              reason: "",
              rule: SENTENCE,
              review_failed: false,
              why_failed: null,
              app: "Email",
              lines: [],
            },
          },
          status: "dismissed",
          lifecycle: { status: "dismissed", allow_next_time: "saved" },
        },
      }),
    );

    const rules = await within(section).findByRole("table", { name: "Your rules" });
    expect(rules).toHaveTextContent(SENTENCE);
  });
});
