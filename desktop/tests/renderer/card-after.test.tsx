// A decided card retains progress, confirmed acceptance, app links and honest uncertainty; a held
// action's settled words are its settled line's (`settled-line.test.tsx`).
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo, cardOf } from "./open-main-window";
import { engineDoes, openSessionPage } from "./open-session";

const EMAIL: ApprovalCard = { ...structuredClone(PRICING_DRAFT), session_id: "compose-1" };

const LINEAR: ApprovalCard = {
  ...EMAIL,
  id: "card-linear",
  kind: "tool.action",
  account: "Northwind Linear",
  summary: "Make a Linear issue: Acme needs SSO before signing",
  heading: "Create the Linear issue Acme needs SSO before signing",
  email: null,
  yes_word: "Create issue",
  click_only: true,
  tool_action: {
    app: "Linear",
    lines: [
      { label: "Title", value: "Acme needs SSO before signing" },
      { label: "Team", value: "SALES-OPS" },
    ],
  },
};

/** The rep says yes to `card` in the chat Atlas proposed it in, and the engine sends it, with
 * `link` to what it did. */
async function sent(card: ApprovalCard, link: string) {
  return decided(card, "sent", null, link);
}

/** The rep says yes to `card` in the chat Atlas proposed it in, and the engine settles it as
 * `status`, with `problem` and `link`. */
async function decided(
  card: ApprovalCard,
  status: ApprovalCard["status"],
  problem: string | null,
  link: string | null,
) {
  const engine = await yesPressed(card);
  await engineDoes(() => engine.settleCard(card.id, status, problem, link));
  // Decided, it stays in the reply.
  return within(await screen.findByRole("region", { name: cardOf(card.summary) }));
}

/** The rep says yes to `card` in the chat Atlas proposed it in; the engine that took it. */
async function yesPressed(card: ApprovalCard) {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Do it{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "DraftExternalMessage", {});
    run.toolComplete("call-1", "DraftExternalMessage", true, "Proposed.");
    run.proposeCard("call-1", { ...structuredClone(card), session_id: run.sessionId });
    run.complete("It waits for your yes.");
  });
  const shown = within(await screen.findByRole("region", { name: cardOf(card.summary) }));
  await opened.user.click(shown.getByRole("button", { name: card.yes_word }));
  await waitFor(() => expect(engine.decisions).toHaveLength(1));
  return engine;
}

describe("after a yes", () => {
  it.each([
    ["Gmail", EMAIL, "https://mail.google.com/mail/u/0/#all/thread-1"],
    ["Google Calendar", { ...EMAIL, id: "card-cal" }, "https://calendar.google.com/event?eid=1"],
    ["HubSpot", { ...EMAIL, id: "card-crm" }, "https://app.hubspot.com/contacts/1/record/0-1/2"],
    ["Linear", LINEAR, "https://linear.app/northwind/issue/SALES-12"],
  ])("a sent card opens what it did in %s", async (app, card, link) => {
    const shown = await sent({ ...card, link_app: app }, link);

    const open = await shown.findByRole("link", { name: `Open in ${app}` });
    expect(open).toHaveAttribute("href", link);
    expect(open).toHaveAttribute("target", "_blank");
  });

  it.each([
    ["a link that isn't https", { ...EMAIL, link_app: "Gmail" }, "javascript:alert(1)"],
    ["a card with no app to open in", EMAIL, "https://mail.google.com/mail/u/0/#all/thread-1"],
  ])("says nothing to open for %s", async (_case, card, link) => {
    const shown = await sent(card, link);
    expect(shown.getByRole("status")).toHaveTextContent("Sent");
    expect(shown.queryByRole("link", { name: /^Open in/ })).toBeNull();
  });

  it("says it is still going while the engine sends it", async () => {
    const shown = await decided(EMAIL, "sending", null, null);
    expect(shown.getByText("Sending…")).toBeVisible();
  });

  it("shows the mailbox save's progress without claiming a message is sending", async () => {
    // The engine's own words for what it is doing, whatever they are.
    const progress = "What Atlas is doing with it now.";
    const engine = await yesPressed(EMAIL);
    await engineDoes(() => {
      engine.kept.set(EMAIL.id, { drafts: { mailbox: null }, ending: null });
      engine.settleCard(EMAIL.id, "sending", progress);
    });
    const shown = within(await screen.findByRole("region", { name: cardOf(EMAIL.summary) }));
    expect(shown.getByRole("status")).toHaveTextContent("Working…");
    expect(shown.getByText(progress)).toBeVisible();
    expect(shown.queryByText("Sending…")).toBeNull();
    expect(shown.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("says who is rate limiting its send and counts down to when Atlas tries again (Grok Bot's line)", async () => {
    const engine = await yesPressed(EMAIL);
    // The clock is faked only once the typing is done (user-event hangs under fake timers).
    vi.useFakeTimers();
    try {
      await engineDoes(() => engine.rateLimit(EMAIL.id, "Gmail", Date.now() / 1000 + 30));

      const shown = within(screen.getByRole("region", { name: cardOf(EMAIL.summary) }));
      expect(shown.getByRole("status")).toHaveTextContent("Retrying in 30 s");
      // The engine's words for who is rate limiting it.
      expect(shown.getByText(engine.outcome(EMAIL.id).why ?? "")).toBeVisible();

      await act(() => vi.advanceTimersByTimeAsync(5_000));
      expect(shown.getByRole("status")).toHaveTextContent("Retrying in 25 s");
    } finally {
      vi.useRealTimers();
    }
  });

  it("says when Atlas can't tell whether it went, and where to look", async () => {
    const words = "Atlas can't tell whether it went: check your Sent folder.";
    const shown = await decided(EMAIL, "unknown", words, null);
    expect(shown.getByText(words)).toBeVisible();
    expect(shown.queryByText("Sending…")).toBeNull();
  });
});

describe("a tool action's card", () => {
  it("asks its question, says no summary under it, and folds the action's lines under Details", async () => {
    const engine = new FakeEngine();
    engine.waiting({
      ...structuredClone(LINEAR),
      heading: "Allow Atlas to create the Linear issue Acme needs SSO before signing?",
    });
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    const shown = within(await screen.findByRole("region", { name: cardOf(LINEAR.summary) }));

    expect(
      shown.getByRole("heading", {
        name: "Allow Atlas to create the Linear issue Acme needs SSO before signing?",
      }),
    ).toBeVisible();
    expect(shown.queryByText(LINEAR.summary)).toBeNull();
    expect(shown.getByText("Linear")).toBeVisible();
    const team = shown.getByText("SALES-OPS");
    expect(team).not.toBeVisible();
    await user.click(shown.getByText("Details"));
    expect(team).toBeVisible();
  });
});

it("a card set aside in a chat says when it's back, and Bring it back now waits for the yes again", async () => {
  // Live 2026-10-20 such a card showed no keys while its chat read "needs you".
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Email Priya{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", { ...structuredClone(EMAIL), session_id: run.sessionId });
    run.complete("It waits for your yes.");
  });
  const shown = within(await screen.findByRole("region", { name: cardOf(EMAIL.summary) }));
  await opened.user.click(shown.getByRole("button", { name: "Not now" }));
  expect(await shown.findByText(/^Set aside\. Back /)).toBeInTheDocument();
  expect(shown.queryByRole("button", { name: EMAIL.yes_word })).toBeNull();

  await opened.user.click(shown.getByRole("button", { name: "Bring it back now" }));
  await waitFor(() =>
    expect(engine.decisions.map((d) => d.decision)).toEqual(["not_now", "back_now"]),
  );
  expect(await shown.findByRole("button", { name: EMAIL.yes_word })).toBeInTheDocument();
});
