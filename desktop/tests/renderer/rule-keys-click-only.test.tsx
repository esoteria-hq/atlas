// Always allow and Never change what Atlas does from then on: only a click saves either, never the
// user's voice, on a held action's card and on an Auto Review card.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard, AutoReviewBlock } from "../../src/contract/generated";
import { UNDO_MS } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { engineDoes, messageBox, wait } from "./open-session";
import { cardOf, openMainWindow, pickMore } from "./open-main-window";
import { EMAIL } from "./spoken-cards";

const COMMAND: ApprovalCard = {
  ...EMAIL,
  id: "card-command",
  kind: "tool.action",
  summary: "Run a command on your computer",
  body: { kind: "tool.action", tool_action: { app: "Atlas", lines: [] } },
  yes_word: "Allow once",
  no_word: "Deny",
  always_allow: true,
  never_allow: true,
};

const BLOCK: AutoReviewBlock = {
  reason: "This moves the Acme pilot to Contract sent. Nobody asked for that change.",
  rule: "Update deal stages in HubSpot when the user asks",
  review_failed: false,
  why_failed: null,
  app: "CRM",
  lines: [{ label: "Changes", value: '{"stage": "Contract sent"}' }],
};

const REVIEWED: ApprovalCard = {
  ...EMAIL,
  id: "card-reviewed",
  kind: "auto_review.action",
  summary: "Change Acme pilot in HubSpot: stage to Contract sent",
  body: { kind: "auto_review.action", auto_review: BLOCK },
  yes_word: "Allow once",
};

const SAID = [
  ["Always allow", "Always allow"],
  ["always allow it", "Always allow"],
  ["Never", "Never"],
  ["never allow it", "Never"],
  ["never", "Never"],
] as const;

beforeEach(() => void vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => void vi.useRealTimers());

const ruleDecisions = (engine: FakeEngine) =>
  engine.decisions.filter((d) => d.decision === "always_allow" || d.decision === "never");

async function litInChat(card: ApprovalCard) {
  const engine = new FakeEngine();
  const page = await openMainWindow({ engine });
  await page.user.type(messageBox(), "Do it{Enter}");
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
  await waitFor(() => expect(document.querySelector(".dotlight")?.contains(shown)).toBe(true));
  return { ...page, engine, card: shown };
}

async function litOnApprovals(card: ApprovalCard) {
  const engine = new FakeEngine();
  engine.cards.set(card.id, { ...structuredClone(card), place: "approvals" });
  const page = await openMainWindow({ engine });
  await page.user.click(screen.getByRole("button", { name: /^Needs you/ }));
  const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
  await waitFor(() => expect(document.querySelector(".dotlight")?.contains(shown)).toBe(true));
  return { ...page, engine, card: shown };
}

const sayLine = (card: HTMLElement) =>
  card.closest("[data-card]")?.querySelector("[data-card-say]")?.textContent ?? "";

describe.each([
  ["a command card in a chat", () => litInChat(COMMAND)],
  ["a command card on Approvals", () => litOnApprovals(COMMAND)],
  ["an Auto Review card in a chat", () => litInChat(REVIEWED)],
])("%s, lit", (_, lit) => {
  it("never offers Always allow or Never to say, and saying either saves no rule", async () => {
    const { engine, say, card } = await lit();
    expect(sayLine(card)).toMatch(/and say/);
    expect(sayLine(card)).not.toMatch(/Always|Never/);

    for (const [words, key] of SAID) {
      engine.reader.fits(words, key);
      expect((await say(words, undefined, false)).kind).not.toBe("acted");
    }
    await wait(UNDO_MS);

    expect(ruleDecisions(engine)).toEqual([]);
  });
});

describe("the same keys clicked", () => {
  it("save Always allow on a command card", async () => {
    const { engine, user, card } = await litOnApprovals(COMMAND);
    await pickMore(user, card, "Always allow");
    await waitFor(() =>
      expect(ruleDecisions(engine).map((d) => d.decision)).toEqual(["always_allow"]),
    );
  });

  it("save Never on a command card", async () => {
    const { engine, user, card } = await litOnApprovals(COMMAND);
    await pickMore(user, card, "Never");
    await waitFor(() => expect(ruleDecisions(engine).map((d) => d.decision)).toEqual(["never"]));
  });

  it("save Always allow on an Auto Review card", async () => {
    const { engine, user, card } = await litInChat(REVIEWED);
    await user.click(within(card).getByRole("button", { name: "Always allow" }));
    await waitFor(() =>
      expect(ruleDecisions(engine).map((d) => d.decision)).toEqual(["always_allow"]),
    );
  });
});
