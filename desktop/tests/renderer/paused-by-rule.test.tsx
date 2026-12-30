// A card the user's own Ask first rule paused.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { engineDoes, messageBox } from "./open-session";
import { openMainWindow, railTo, settingsTo, cardOf, reachAtlas } from "./open-main-window";

const ASK = "Always ask me before emailing anyone at Acme.";
const NOW = Date.UTC(2026, 10, 2, 14, 14) / 1000;

const BASE: ApprovalCard = {
  id: "card-1",
  session_id: "session-1",
  kind: "email.send",
  account: "maya@northwind.io",
  summary: "Email to dana@acme.com: Following up on the pilot",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: { kind: "tool.action", tool_action: { app: "Atlas", lines: [] } },
  proposed_at: NOW,
  click_only: false,
  yes_word: "Send",
  paused_by_rule: ASK,
  place: "approvals",
  category: "answer",
};

const EMAIL: ApprovalCard = {
  ...BASE,
  body: {
    kind: "email.send",
    email: {
      to: ["dana@acme.com"],
      cc: [],
      bcc: [],
      subject: "Following up on the pilot",
      body: "Hi Dana, thanks for the call today.",
      thread_id: null,
    },
  },
  draft_mode: "draft",
  auto_review_reason: `Your Ask first rule “${ASK}” asks you first.`,
};

const SLACK: ApprovalCard = {
  ...BASE,
  kind: "slack.send",
  summary: "Slack message to #acme-deal in Northwind",
  body: {
    kind: "slack.send",
    slack: {
      workspace: "Northwind",
      workspace_address: "northwind.slack.com",
      destination: {
        channel_id: "C0ACME",
        label: "#acme-deal",
        kind: "channel",
        shared: false,
        members: 4,
      },
      thread: null,
      text: "Pricing is out to Dana.",
      markup: "Pricing is out to Dana.",
      warnings: [],
    },
  },
  draft_mode: "draft",
};

const TEXT: ApprovalCard = {
  ...BASE,
  kind: "imessage.send",
  account: "Maya's MacBook Pro",
  summary: "Text to Dana",
  body: {
    kind: "imessage.send",
    text_message: {
      mac: "Maya's MacBook Pro",
      to: "Dana",
      group: false,
      people: ["+15551234567"],
      replying_to: null,
      text: "Pricing is in your inbox.",
    },
  },
};

const INVITE: ApprovalCard = {
  ...BASE,
  kind: "calendar.change",
  summary: "Invite dana@acme.com: Acme pilot review",
  yes_word: "Book",
  body: {
    kind: "calendar.change",
    calendar: {
      action: "create",
      title: "Acme pilot review",
      start: "2026-11-03T15:00:00-05:00",
      end: "2026-11-03T15:30:00-05:00",
      attendees: ["dana@acme.com"],
      location: "",
      description: "",
      response: null,
    },
  },
};

const WEBSITE: ApprovalCard = {
  ...BASE,
  kind: "browser.send",
  account: "www.linkedin.com",
  summary: "LinkedIn message to Dana Reyes",
  body: {
    kind: "browser.send",
    browser: {
      url: "https://www.linkedin.com/sales/inbox/compose",
      site: "LinkedIn",
      title: "Message Dana Reyes",
      button: "Send",
      fields: [{ label: "Message", value: "Hi Dana, pricing is in your inbox." }],
    },
  },
};

const HELD: ApprovalCard = {
  ...BASE,
  kind: "tool.action",
  account: "Northwind Linear",
  summary: "Comment on ACME-12: Pricing sent",
  heading: "Allow Atlas to comment in Linear?",
  yes_word: "Allow",
  no_word: "Deny",
  always_allow: false,
  body: {
    kind: "tool.action",
    tool_action: { app: "Linear", lines: [{ label: "Comment", value: "Pricing sent" }] },
  },
};

const REVIEWED: ApprovalCard = {
  ...BASE,
  kind: "auto_review.action",
  account: "Salesforce",
  summary: "Close the Acme opportunity as Won",
  heading: "Allow Atlas to make changes in Salesforce?",
  yes_word: "Allow",
  no_word: "Deny",
  always_allow: false,
  body: {
    kind: "auto_review.action",
    auto_review: {
      reason: `Your Ask first rule “${ASK}” asks you first.`,
      rule: null,
      review_failed: false,
      why_failed: null,
      app: "Salesforce",
      lines: [{ label: "Changes", value: '{"stage": "Closed won"}' }],
    },
  },
};

const KINDS = [
  ["an Auto Review card", REVIEWED],
  ["a held action", HELD],
  ["an email draft", EMAIL],
  ["a Slack draft", SLACK],
  ["a text", TEXT],
  ["a calendar invite", INVITE],
  ["a website send", WEBSITE],
] as const;

async function inChat(card: ApprovalCard, engine = new FakeEngine()) {
  const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
  reachAtlas();
  await page.user.type(messageBox(), "Follow up with Dana{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", {
      ...structuredClone(card),
      place: "chat",
      session_id: run.sessionId,
    });
    run.complete("It waits for you.");
  });
  const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
  return { ...page, engine, card: shown };
}

async function onApprovals(card: ApprovalCard) {
  const engine = new FakeEngine();
  engine.cards.set(card.id, { ...structuredClone(card), place: "approvals" });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
  return { ...page, engine, card: shown };
}

const ruleBox = (card: HTMLElement) =>
  within(card).getByRole("region", { name: cardOf("Paused by your Ask first rule") });

describe.each(KINDS)("%s an Ask first rule paused", (_, paused) => {
  it("shows the rule in a rule box with Edit rule, once, and no Always allow", async () => {
    const { card } = await inChat(paused);

    expect(ruleBox(card)).toHaveTextContent(ASK);
    expect(within(ruleBox(card)).getByRole("button", { name: "Edit rule" })).toBeVisible();
    expect(within(card).getAllByText(ASK, { exact: false })).toHaveLength(1);
    expect(within(card).queryByRole("button", { name: "Always allow" })).toBeNull();
  });

  it("declines with Not now, which dismisses it", async () => {
    const { card, engine, user } = await inChat(paused);

    expect(within(card).queryByRole("button", { name: /^(Deny|Dismiss)$/ })).toBeNull();
    await user.click(within(card).getByRole("button", { name: "Not now" }));

    await waitFor(() =>
      expect(engine.decisions.at(-1)).toMatchObject({ approval_id: "card-1", decision: "dismiss" }),
    );
  });
});

describe("a paused card's Not now, once settled in a chat", () => {
  it.each([
    ["a held action", HELD, "Denied"],
    ["an email draft", EMAIL, "Dismissed"],
  ] as const)("reads as a Deny's would on %s", async (_, paused, pill) => {
    const { card, engine, user } = await inChat(paused);
    await user.click(within(card).getByRole("button", { name: "Not now" }));
    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("dismiss"));

    const decided = engine.cards.get("card-1");
    if (!decided) throw new Error("the engine holds no card-1");
    await engineDoes(() => {
      const now: ApprovalCard = {
        ...decided,
        status: "dismissed",
        lifecycle: { status: "dismissed", decided_by: "pressed" },
      };
      engine.publish(now.session_id, "approval.update", { card: structuredClone(now) });
    });

    const settled = await screen.findByRole("region", { name: cardOf(paused.summary) });
    await waitFor(() =>
      expect(within(settled).getByRole("status").querySelector("[data-tone]")).toHaveTextContent(
        pill,
      ),
    );
  });
});

describe("a paused card on Approvals", () => {
  it("has one Not now, the decline, which dismisses it", async () => {
    const { card, engine, user } = await onApprovals(HELD);

    expect(within(card).getAllByRole("button", { name: "Not now" })).toHaveLength(1);
    await user.click(within(card).getByRole("button", { name: "Not now" }));

    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("dismiss"));
  });
});

describe("Edit rule", () => {
  it("opens Settings → Auto-review with that rule open to edit", async () => {
    const engine = new FakeEngine();
    engine.autoReview.seed("Send my follow-up emails without asking", "allow_automatically");
    engine.autoReview.seed(ASK, "ask_first");
    const { card, user } = await inChat(EMAIL, engine);

    await user.click(within(ruleBox(card)).getByRole("button", { name: "Edit rule" }));

    const section = await screen.findByRole("region", { name: cardOf("Auto-review") });
    const rule = await within(section).findByRole("textbox", { name: "Rule" });
    expect(rule).toHaveValue(ASK);
    expect(rule).toHaveFocus();
  });

  it.each([
    ["Settings read the rules already", true],
    ["Settings reads the rules as it opens", false],
  ])("brings that rule into view past a long list (%s)", async (_, readBefore) => {
    const scrolled: Element[] = [];
    const had = Object.getOwnPropertyDescriptor(Element.prototype, "scrollIntoView");
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled.push(this);
    };
    try {
      const engine = new FakeEngine();
      for (let n = 1; n <= 15; n++)
        engine.autoReview.seed(`Send follow-up ${n} without asking`, "allow_automatically");
      engine.autoReview.seed(ASK, "ask_first");
      engine.cards.set(HELD.id, { ...structuredClone(HELD), place: "approvals" });
      const { user } = await openMainWindow({ engine, sources: new FakeSettings().sources });
      if (readBefore) {
        await settingsTo(user, "Auto-review");
        await screen.findByRole("table", { name: "Your rules" });
      }
      await railTo(user, /^Needs you/);
      const card = await screen.findByRole("region", { name: cardOf(HELD.summary) });

      await user.click(within(ruleBox(card)).getByRole("button", { name: "Edit rule" }));

      const rule = await screen.findByRole("textbox", { name: "Rule" });
      expect(rule).toHaveFocus();
      await waitFor(() => expect(scrolled.at(-1)).toBe(rule));
    } finally {
      if (had) Object.defineProperty(Element.prototype, "scrollIntoView", had);
      else delete (Element.prototype as Partial<Element>).scrollIntoView;
    }
  });
});
