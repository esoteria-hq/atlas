// Every card says how it stands in the pill at the right of its top line; no full-width status box.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, CardLifecycle, Worth } from "../../src/contract/generated";
import type { Connector } from "../../src/renderer/api/connectors";
import { lostAppOf } from "../../src/renderer/app/approvals/lost-app";
import { atlasWork } from "./fake-atlas-work";
import type { Kept } from "./fake-card-outcome";
import { FakeEngine } from "./fake-engine";
import { wireRecord } from "./fake-trail-engine";
import { moreItems, openMainWindow, railTo, cardOf, actOf } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";
import { atMidday } from "./midday";

atMidday();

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
  kind: "email.send",
  account: "rowan@example.com",
  summary: "",
  status: "pending",
  lifecycle: { status: "pending" },
  edited: false,
  body: { kind: "tool.action", tool_action: { app: "Atlas", lines: [] } },
  value: GROW,
  proposed_at: Date.now() / 1000,
  click_only: false,
  yes_word: "Send",
  no_word: "Dismiss",
  place: "approvals",
  category: "answer",
};

interface Kind {
  card: ApprovalCard;
  working: string;
  done: string;
  failed: string;
  app: string;
}

const EMAIL: Kind = {
  card: {
    ...BASE,
    id: "card-email",
    summary: "Email to dana@acme.com: Following up on the pilot",
    heading: "Following up on the pilot",
    body: {
      kind: "email.send",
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
    },
  },
  working: "Sending…",
  done: "Sent",
  failed: "Didn't send",
  app: "Google",
};

const SLACK: Kind = {
  card: {
    ...BASE,
    id: "card-slack",
    kind: "slack.send",
    summary: "Slack message to #deals in Esoteria",
    heading: "Globex renewal: terms sent to Marcus",
    body: {
      kind: "slack.send",
      slack: {
        workspace: "Esoteria",
        workspace_address: "esoteria.slack.com",
        destination: {
          channel_id: "C0DEALS",
          label: "#deals",
          kind: "channel",
          shared: false,
          members: 6,
        },
        thread: null,
        text: "Globex renewal: terms sent to Marcus.",
        markup: "Globex renewal: terms sent to Marcus.",
        warnings: [],
      },
    },
  },
  working: "Sending…",
  done: "Sent",
  failed: "Didn't send",
  app: "Slack",
};

const CALENDAR: Kind = {
  card: {
    ...BASE,
    id: "card-calendar",
    kind: "calendar.change",
    summary: "Book Acme pricing",
    heading: "Acme pricing",
    body: {
      kind: "calendar.change",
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
    },
    yes_word: "Book",
  },
  working: "Booking…",
  done: "Booked",
  failed: "Didn't book",
  app: "Google",
};

const MONEY: Kind = {
  card: {
    ...BASE,
    id: "card-money",
    kind: "finance.buy",
    account: "Ramp",
    summary: "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00",
    heading: "Allow Atlas to buy a SaaStr Annual 2027 ticket?",
    body: {
      kind: "finance.buy",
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
    },
    click_only: true,
    yes_word: "Buy",
    yes_key: "Buy $399.00",
  },
  working: "Buying…",
  done: "Bought",
  failed: "Didn't buy",
  app: "Ramp",
};

const KINDS = { email: EMAIL, Slack: SLACK, calendar: CALENDAR, money: MONEY };

const REASON = "The provider refused it.";

const STOPPED = "This didn't go through, and nothing changed.";

function pillOf(card: HTMLElement) {
  const pills = card.querySelectorAll<HTMLElement>("[data-card-state]");
  expect(pills).toHaveLength(1);
  const pill = pills[0] as HTMLElement;
  return {
    words: pill.textContent,
    tone: pill.dataset.cardState,
    icon: pill.querySelector("[data-icon]")?.getAttribute("data-icon"),
    onTopLine:
      !!within(card).queryByRole("heading") &&
      !!(
        pill.compareDocumentPosition(within(card).getByRole("heading")) &
        Node.DOCUMENT_POSITION_FOLLOWING
      ),
  };
}

function nothingUnderKeys(card: HTMLElement) {
  const shown = card.cloneNode(true) as HTMLElement;
  for (const toggle of shown.querySelectorAll("button[aria-controls]")) {
    if (toggle.textContent !== "Details") continue;
    shown.querySelector(`[id="${toggle.getAttribute("aria-controls")}"]`)?.remove();
    toggle.remove();
  }
  const keys = within(shown).queryAllByRole("button");
  const last = keys.at(-1);
  if (!last) return;
  const text = shown.textContent ?? "";
  const after = text.slice(
    text.lastIndexOf(last.textContent ?? "") + (last.textContent ?? "").length,
  );
  expect(after.trim()).toBe("");
}

const times = (card: HTMLElement, words: string) =>
  (card.textContent ?? "").split(words).length - 1;

function connectedEngine(): FakeEngine {
  const engine = new FakeEngine();
  engine.connect("rowan@example.com");
  engine.connectSlack("rowan@example.com", "Rowan", {
    name: "Esoteria",
    address: "esoteria.slack.com",
  });
  return engine;
}

async function inChat(card: ApprovalCard) {
  const engine = connectedEngine();
  const page = await openMainWindow({ engine });
  await page.user.type(messageBox(), "Take care of Acme{Enter}");
  const run = await engine.nextRun();
  const placed = { ...structuredClone(card), place: "chat" as const, session_id: run.sessionId };
  await engineDoes(() => {
    run.proposeCard("call-1", placed);
    run.complete("It waits for you.");
  });
  const region = () => screen.findByRole("region", { name: cardOf(card.summary) });
  await region();
  const settle = async (now: Partial<ApprovalCard>, kept?: Kept) => {
    await engineDoes(() => {
      const status = now.status ?? placed.status;
      const lifecycle =
        now.lifecycle ?? (now.status ? ({ status } as CardLifecycle) : placed.lifecycle);
      const next = { ...placed, ...now, status, lifecycle };
      engine.cards.set(card.id, next);
      if (kept) engine.kept.set(card.id, kept);
      engine.publish(run.sessionId, "approval.update", { card: structuredClone(next) });
    });
    return region();
  };
  return { engine, page, region, settle };
}

async function onNeedsYou(
  card: ApprovalCard,
  now: Partial<ApprovalCard> = {},
  engine = connectedEngine(),
) {
  const base = structuredClone(card);
  const status = now.status ?? base.status;
  const lifecycle = now.lifecycle ?? (now.status ? ({ status } as CardLifecycle) : base.lifecycle);
  engine.cards.set(card.id, { ...base, place: "approvals", ...now, status, lifecycle });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  return { engine, page };
}

async function updateRow(card: ApprovalCard) {
  const updates = await screen.findByRole("region", { name: cardOf("Action updates") });
  return within(updates).getByRole(
    "listitem",
    card.heading !== undefined ? { name: card.heading } : undefined,
  );
}

describe.each(Object.entries(KINDS))("the %s card", (_, kind) => {
  const { card } = kind;
  const stuck = {
    status: "failed",
    lifecycle: { status: "failed", stuck: true, problem: REASON },
  } as const;

  describe("waiting on the user", () => {
    it("on Needs you shows its worth in the pill, as now", async () => {
      await onNeedsYou(card);
      const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
      expect(shown.querySelector("[data-card-state]")).toBeNull();
      expect(shown).toHaveTextContent("$22,500 Grow");
    });

    it("in a chat shows no pill: a chat card carries no worth", async () => {
      const { region } = await inChat(card);
      const shown = await region();
      expect(shown.querySelector("[data-card-state]")).toBeNull();
      expect(shown).not.toHaveTextContent("Grow");
      expect(shown).not.toHaveTextContent("Answer");
    });
  });

  describe("working on it", () => {
    it("in a chat says so in a grey pill with a clock, and nothing under its keys", async () => {
      const { settle } = await inChat(card);
      const shown = await settle({ status: "sending" });
      expect(pillOf(shown)).toEqual({
        words: kind.working,
        tone: "working",
        icon: "clock",
        onTopLine: true,
      });
      expect(times(shown, kind.working)).toBe(1);
      nothingUnderKeys(shown);
    });

    it("on Needs you says so on its row under Action updates", async () => {
      await onNeedsYou(card, {
        status: "sending",
        lifecycle: { status: "sending", decided_at: Date.now() / 1000 },
      });
      const row = await updateRow(card);
      expect(pillOf(row)).toMatchObject({ words: kind.working, tone: "working", icon: "clock" });
    });
  });

  describe("done", () => {
    it("in a chat shrinks to its receipt line, the pill green with a tick", async () => {
      const { settle } = await inChat(card);
      const shown = await settle({
        status: "sent",
        lifecycle: { status: "sent", decided_by: "pressed" },
      });
      expect(within(shown).queryByRole("heading")).toBeNull();
      const pill = pillOf(shown);
      expect(pill).toMatchObject({ words: kind.done, tone: "success", icon: "check" });
    });

    it("on Needs you its receipt line's pill says the outcome, then its worth after a dot", async () => {
      await onNeedsYou(card, {
        status: "sent",
        lifecycle: {
          status: "sent",
          decided_by: "pressed",
          decided_at: Date.now() / 1000,
        },
      });
      const row = await updateRow(card);
      const outcome = kind.done === "Sent" ? "Sent on your yes" : kind.done;
      expect(pillOf(row)).toMatchObject({
        words: `${outcome} · $22,500 Grow`,
        tone: "success",
        icon: "check",
      });
      expect(row).toHaveTextContent(card.heading ?? "");
    });
  });

  describe("failed", () => {
    it("in a chat says so in a dark-red pill with an alert, its reason one line under the heading", async () => {
      const { settle } = await inChat(card);
      const shown = await settle(stuck);
      expect(pillOf(shown)).toEqual({
        words: kind.failed,
        tone: "failure",
        icon: "alert",
        onTopLine: true,
      });
      const reason = within(shown).getByText(REASON);
      expect(reason.previousElementSibling).toBe(within(shown).getByRole("heading"));
      expect(times(shown, REASON)).toBe(1);
      expect(shown).not.toHaveTextContent(`${kind.failed}:`);
      nothingUnderKeys(shown);
      expect(within(shown).getAllByRole("button").at(-1)).toHaveTextContent("Try again");
    });

    it("on Needs you, with no fix it can name, keeps Try again as the main key", async () => {
      await onNeedsYou(card, stuck);
      const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
      expect(pillOf(shown)).toMatchObject({
        words: kind.failed,
        tone: "failure",
        icon: "alert",
      });
      expect(within(shown).getByText(REASON)).toBeVisible();
      nothingUnderKeys(shown);
      const keys = within(shown).getAllByRole("button");
      expect(keys.at(-1)).toHaveTextContent("Try again");
      expect(keys.at(-1)).toHaveAttribute("data-variant", "yes");
    });

    it("on Needs you says the engine's line under the heading, then the reason, once", async () => {
      await onNeedsYou(card, { ...stuck, lifecycle: { ...stuck.lifecycle, stopped_on: STOPPED } });
      const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
      const line = within(shown).getByText(STOPPED);
      expect(line.previousElementSibling).toBe(within(shown).getByRole("heading"));
      expect(line.nextElementSibling).toBe(within(shown).getByText(REASON));
      expect(within(shown).getByText(REASON)).toBeVisible();
      expect(times(shown, STOPPED)).toBe(1);
      expect(times(shown, REASON)).toBe(1);
      nothingUnderKeys(shown);
    });

    it("on Needs you says a reason that is the engine's line once, and nothing after a line alone", async () => {
      await onNeedsYou(card, {
        ...stuck,
        lifecycle: { ...stuck.lifecycle, problem: STOPPED, stopped_on: STOPPED },
      });
      const same = await screen.findByRole("region", { name: cardOf(card.summary) });
      expect(times(same, STOPPED)).toBe(1);
      cleanup();

      await onNeedsYou(card, {
        ...stuck,
        lifecycle: { ...stuck.lifecycle, problem: null, stopped_on: STOPPED },
      });
      const alone = await screen.findByRole("region", { name: cardOf(card.summary) });
      expect(within(alone).getByText(STOPPED).nextElementSibling).toBeNull();
    });

    it("on Needs you shows a long reason's first line, the rest under Details with its lines", async () => {
      const rest = "Its answer: the address isn't one it knows.\nNothing was sent.";
      await onNeedsYou(card, {
        ...stuck,
        lifecycle: { ...stuck.lifecycle, problem: `${REASON}\n${rest}`, stopped_on: STOPPED },
      });
      const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
      expect(within(shown).getByText(STOPPED).nextElementSibling).toBe(
        within(shown).getByText(REASON),
      );
      const details = within(shown).getAllByRole("button", { name: "Details" })[0] as HTMLElement;
      fireEvent.click(details);
      const more = [...shown.querySelectorAll("p")].find((line) => line.textContent === rest);
      expect(more).toHaveClass("whitespace-pre-wrap");
    });

    it("in a chat, settled once dismissed and opened again, says its reason once", async () => {
      const { page, settle } = await inChat(card);
      const shown = await settle({
        status: "failed",
        lifecycle: {
          status: "failed",
          stuck: false,
          problem: REASON,
          stopped_on: STOPPED,
        },
      });
      expect(within(shown).queryByRole("heading")).toBeNull();
      await page.user.click(within(shown).getByRole("button", { name: "Show the card" }));
      expect(within(shown).getByRole("heading")).toBeVisible();
      expect(times(shown, REASON)).toBe(1);
    });

    it("on Needs you's Action updates says the engine's line and its reason once", async () => {
      await onNeedsYou(card, {
        status: "failed",
        lifecycle: {
          status: "failed",
          problem: REASON,
          stopped_on: STOPPED,
          decided_at: Date.now() / 1000,
        },
      });
      const row = await updateRow(card);
      expect(within(row).getByText(STOPPED).nextElementSibling).toBe(within(row).getByText(REASON));
      expect(times(row, REASON)).toBe(1);
    });

    it("on Home, holding Atlas's work up, reads the same", async () => {
      const engine = new FakeEngine();
      engine.cards.set(card.id, { ...structuredClone(card), place: "approvals", ...stuck });
      await openMainWindow({ engine });
      const held = await screen.findByRole("region", { name: cardOf("Stopping Atlas") });
      const shown = await within(held).findByRole("region", { name: cardOf(card.summary) });
      expect(pillOf(shown)).toMatchObject({
        words: kind.failed,
        tone: "failure",
        icon: "alert",
      });
      expect(within(shown).getByText(REASON)).toBeVisible();
      nothingUnderKeys(shown);
    });
  });

  describe("closed without going", () => {
    it.each([
      [
        "Dismissed",
        { status: "dismissed", lifecycle: { status: "dismissed", decided_by: "pressed" } },
      ],
      [
        "Expired",
        { status: "dismissed", lifecycle: { status: "dismissed" } },
        { drafts: null, ending: { kind: "expired", waited: 1800 } },
      ],
    ] as const)("in a chat shrinks to a grey %s pill", async (word, now, kept?: Kept) => {
      const { settle } = await inChat(card);
      const shown = await settle(now, kept);
      expect(pillOf(shown)).toMatchObject({ words: word, tone: "quiet", icon: "x" });
    });

    it("on Needs you its row says Dismissed in grey", async () => {
      await onNeedsYou(card, {
        status: "dismissed",
        lifecycle: {
          status: "dismissed",
          decided_by: "pressed",
          decided_at: Date.now() / 1000,
        },
      });
      const row = await updateRow(card);
      expect(pillOf(row)).toMatchObject({ words: "Dismissed", tone: "quiet", icon: undefined });
      expect(row.querySelector("[data-card-state]")).toHaveClass("text-ink-3");
    });
  });
});

describe("a failure whose reason has a fix", () => {
  it("makes reconnecting the lost app the main key, Try again behind More (three keys)", async () => {
    const engine = new FakeEngine();
    const slack = engine.connectSlack("rowan@example.com", "Rowan", {
      name: "Esoteria",
      address: "esoteria.slack.com",
    });
    engine.lose(slack.id, "Slack says Atlas's token was revoked.");
    const { page } = await onNeedsYou(
      SLACK.card,
      {
        status: "failed",
        lifecycle: { status: "failed", stuck: true, problem: "Slack isn't connected any more." },
      },
      engine,
    );
    const shown = await screen.findByRole("region", { name: cardOf(SLACK.card.summary) });
    const reconnect = await within(shown).findByRole("button", { name: "Reconnect Slack" });
    const keys = within(shown)
      .getAllByRole("button")
      .map((key) => key.getAttribute("aria-label") ?? key.textContent);
    expect(keys.slice(-4)).toEqual(["More", "Not now", "Discard", "Reconnect Slack"]);
    expect(await moreItems(page.user, shown)).toEqual(["Try again"]);
    expect(reconnect).toHaveAttribute("data-variant", "yes");

    await page.user.click(reconnect);
    expect(await screen.findByRole("dialog", { name: "Reconnect Slack" })).toBeVisible();
  });

  it("names the mailbox's app when an email's Google sign-in ran out", async () => {
    const engine = new FakeEngine();
    engine.connect("rowan@example.com");
    engine.signedOut("rowan@example.com", "Google no longer accepts Atlas's sign-in.");
    await onNeedsYou(
      EMAIL.card,
      {
        status: "failed",
        lifecycle: {
          status: "failed",
          stuck: true,
          problem: "Google no longer accepts Atlas's sign-in.",
        },
      },
      engine,
    );
    const shown = await screen.findByRole("region", { name: cardOf(EMAIL.card.summary) });
    await within(shown).findByRole("button", { name: "Reconnect Google" });
    expect(
      within(shown)
        .getAllByRole("button")
        .map((key) => key.getAttribute("aria-label") ?? key.textContent)
        .slice(-4),
    ).toEqual(["More", "Not now", "Discard", "Reconnect Google"]);
  });

  it("never names an app the card didn't act through, though it shares the card's address", () => {
    const slack: Connector = {
      id: "connection-2",
      name: "Slack",
      monogram: "SL",
      shelf: "messaging",
      what: "",
      reads: "",
      status: "need",
      connect: null,
      identity: { connector: "slack", account: "rowan@example.com in Esoteria" },
    };
    const google: Connector = {
      ...slack,
      id: "connection-1",
      name: "Google",
      status: "on",
      identity: { connector: "google", account: "rowan@example.com" },
    };
    expect(lostAppOf(EMAIL.card, [google, slack])).toBeNull();
    expect(lostAppOf(CALENDAR.card, [google, slack])).toBeNull();
    expect(lostAppOf(SLACK.card, [google, slack])).toMatchObject({
      app: { name: "Slack" },
      fix: "Reconnect",
    });
    expect(lostAppOf(EMAIL.card, [{ ...google, status: "need" }, slack])?.app.name).toBe("Google");
    expect(
      lostAppOf(EMAIL.card, [
        { ...google, status: "need", identity: { ...google.identity, account: "dana@acme.com" } },
      ]),
    ).toBeNull();
  });

  it("offers Connect for an app with no connection left, never Try again alone", () => {
    const slackTile: Connector = {
      id: "slack",
      name: "Slack",
      monogram: "SL",
      shelf: "messaging",
      what: "",
      reads: "",
      status: "off",
      connect: null,
      identity: { connector: "slack" },
    };
    const google: Connector = {
      ...slackTile,
      id: "connection-1",
      name: "Google",
      status: "on",
      identity: { connector: "google", account: "rowan@example.com" },
    };
    expect(lostAppOf(SLACK.card, [google, slackTile])).toMatchObject({
      app: { name: "Slack" },
      fix: "Connect",
    });
    expect(lostAppOf(EMAIL.card, [google, slackTile])).toBeNull();
  });
});

describe("a reason longer than one line", () => {
  it("shows its first sentence under the heading and the rest under Details", async () => {
    const long =
      "Slack isn't connected any more. Atlas tried twice, an hour apart, and both times Slack answered token_revoked, which means the workspace took Atlas's access back.";
    const { settle } = await inChat(SLACK.card);
    const shown = await settle({
      status: "failed",
      lifecycle: { status: "failed", stuck: true, problem: long },
    });
    expect(within(shown).getByText("Slack isn't connected any more.")).toBeVisible();
    expect(within(shown).queryByText(/Atlas tried twice/)).not.toBeVisible();
  });
});

describe("Atlas's paused work", () => {
  it("says Paused in an ink pill with the pause mark, its reason one line under the heading", async () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "pilot-stuck",
      {
        title: "Atlas can't read the pilot thread",
        needs_you: true,
        stuck: { fix: "try_again", reason: "Gmail stopped letting Atlas read the thread." },
      },
      { status: "failed" },
    );
    await openMainWindow({ engine });
    const held = await screen.findByRole("region", { name: cardOf("Stopping Atlas") });
    const shown = await within(held).findByRole("region", {
      name: cardOf("Atlas can't read the pilot thread"),
    });
    expect(pillOf(shown)).toEqual({
      words: "Paused",
      tone: "stopped",
      icon: "pause",
      onTopLine: true,
    });
    const reason = within(shown).getByText("Gmail stopped letting Atlas read the thread.");
    expect(reason.previousElementSibling).toBe(within(shown).getByRole("heading"));
    nothingUnderKeys(shown);
  });
});

describe("a Result on Home", () => {
  it.each([
    ["email_draft", "Emailed Dana: Following up on the pilot", /\$22,500.*Grow/, GROW],
    ["slack_send", "Posted in #deals: Globex renewal", null, null],
    ["calendar_change", "Booked Acme pricing with Dana", null, null],
  ] as const)(
    "from %s wears What Atlas did's mark for the same act and its tag: %s",
    async (origin, text, words, value) => {
      const engine = new FakeEngine();
      engine.trail.records = [
        wireRecord({
          id: `card:${origin}`,
          kind: "did",
          text,
          at: Date.now() / 1000 - 60,
          origin,
          out: true,
          seen: false,
          went_without_card: true,
          by: { kind: "auto_review", name: null },
          value,
        }),
      ];
      const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
      const output = await screen.findByRole("region", { name: cardOf("Updates") });
      const row = await within(output).findByRole("button", { name: actOf(text) });
      await user.click(row);
      expect(row).toHaveAttribute("aria-expanded", "true");
      expect(within(output).queryByRole("region", { name: cardOf(text) })).toBeNull();
      expect(within(row).queryByRole("img", { name: "Done" })).toBeNull();
      expect(row.querySelector(".bg-done-soft, .text-done")).toBeNull();
      if (words) expect(row).toHaveTextContent(words);
      else expect(row).not.toHaveTextContent("Answer");
    },
  );

  it("from an invite says the yes its card said gone through, not a fixed Booked", async () => {
    const engine = new FakeEngine();
    const text = "Accepted “Fabrikam intro”";
    engine.trail.records = [
      wireRecord({
        id: "card:calendar",
        kind: "did",
        text,
        at: Date.now() / 1000 - 60,
        origin: "calendar",
        out: true,
        seen: false,
        went_without_card: true,
        by: { kind: "auto_review", name: null },
        yes_word: "Accept",
      }),
    ];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
    const output = await screen.findByRole("region", { name: cardOf("Updates") });
    const row = await within(output).findByRole("button", { name: actOf(text) });
    await user.click(row);
    expect(row).toHaveTextContent(/^Accepted “Fabrikam intro”/);
    expect(row).not.toHaveTextContent("Booked");
  });
});
