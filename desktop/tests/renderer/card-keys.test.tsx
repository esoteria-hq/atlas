// A card's keys by where it is and what it offers (`.scratch/card-parity/issues/04-chat-keys.md`):
// a card in a chat has no Not now (the user's next message already cancels it), Home and Approvals
// keep it; a held card says Allow once only beside Always allow, else Allow. Words from the design page.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, messageBox } from "./open-session";
import { moreItems, openMainWindow, pickMore, railTo, cardOf } from "./open-main-window";

const NOW = Date.UTC(2026, 10, 2, 14, 14) / 1000;

const HELD: ApprovalCard = {
  id: "card-linear",
  session_id: "session-1",
  kind: "tool.action",
  account: "Northwind Linear",
  summary: "Make a Linear issue: Acme needs SSO before signing",
  heading: "Allow Atlas to create the Linear issue Acme needs SSO before signing?",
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
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  browser: null,
  finance: null,
  purchase: null,
  tool_action: {
    app: "Linear",
    lines: [{ label: "Title", value: "Acme needs SSO before signing" }],
  },
  proposed_at: NOW,
  click_only: false,
  yes_word: "Allow once",
  no_word: "Deny",
  always_allow: true,
  place: "approvals",
  category: "answer",
};

/** The engine's view of a held card that can't be always-allowed. */
const ALLOW_ONLY: ApprovalCard = { ...HELD, yes_word: "Allow", always_allow: false };

const keysOf = (card: HTMLElement) =>
  within(card)
    .getAllByRole("button")
    .map((key) => key.getAttribute("aria-label") ?? key.textContent)
    .filter((words) => words !== "Details" && words !== "Close card");

/** `card` raised in a chat, as the engine places it. */
async function inChat(card: ApprovalCard) {
  const engine = new FakeEngine();
  const page = await openMainWindow({ engine });
  await page.user.type(messageBox(), "Note the SSO ask in Linear{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.proposeCard("call-1", {
      ...structuredClone(card),
      place: "chat",
      session_id: run.sessionId,
    });
    run.complete("It waits for your Allow.");
  });
  const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
  return { ...page, engine, card: shown };
}

/** `card` waiting on Needs you, as Approvals and Home show it. */
async function onApprovals(card: ApprovalCard) {
  const engine = new FakeEngine();
  engine.cards.set(card.id, { ...structuredClone(card), place: "approvals" });
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
  return { ...page, engine, card: shown };
}

describe("a card in a chat", () => {
  it("has no Not now: Deny, Always allow, Allow once", async () => {
    const { card } = await inChat(HELD);

    expect(keysOf(card)).toEqual(["Deny", "Always allow", "Allow once"]);
  });

  it("says Allow when it offers no Always allow, which approves it", async () => {
    const { card, engine, user } = await inChat(ALLOW_ONLY);

    expect(keysOf(card)).toEqual(["Deny", "Allow"]);
    await user.click(within(card).getByRole("button", { name: "Allow" }));
    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("approve"));
  });
});

describe("a card on Approvals", () => {
  it("keeps Not now before Deny, and Always allow behind More: three keys", async () => {
    const { card, user, engine } = await onApprovals(HELD);

    expect(keysOf(card)).toEqual(["More", "Not now", "Deny", "Allow once"]);
    // A moved key still does what its own key did.
    await pickMore(user, card, "Always allow");
    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("always_allow"));
  });

  it("says Allow when it offers no Always allow", async () => {
    const { card } = await onApprovals(ALLOW_ONLY);

    expect(keysOf(card)).toEqual(["Not now", "Deny", "Allow"]);
  });
});

/** A Lessons offer: not a held action, so its no is Not now, as an "Add rule?" card's. */
const OFFER: ApprovalCard = {
  ...HELD,
  id: "card-offer",
  kind: "lessons.offer",
  summary: "You left the last 6 cards of CI failure mail from GitHub alone over 2 weeks.",
  heading: "You left the last 6 cards of CI failure mail from GitHub alone over 2 weeks.",
  tool_action: null,
  offer: {
    offer: "stop_bringing",
    said: "You left the last 6 cards of CI failure mail from GitHub alone over 2 weeks.",
    changes: "preferences",
    change: 'Stop bringing me cards like "CI failure mail from GitHub".',
  },
  yes_word: "Stop bringing",
  no_word: "Not now",
  always_allow: false,
};

describe("an offer on Needs you", () => {
  it("has one Not now, its no, and no Deny", async () => {
    const { card, user, engine } = await onApprovals(OFFER);

    expect(keysOf(card)).toEqual(["Not now", "Stop bringing"]);
    await user.click(within(card).getByRole("button", { name: "Not now" }));
    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("dismiss"));
  });
});

/** The one-time Eager offer for a Preference that asks only for more. */
const EAGER: ApprovalCard = {
  ...OFFER,
  id: "card-eager",
  summary: "Bring you more? Eager",
  heading: 'You asked me: "Wants Atlas to be more proactive." Bring you more, on Eager?',
  offer: {
    offer: "set_eager",
    said: 'You asked me: "Wants Atlas to be more proactive." Bring you more, on Eager?',
    changes: "level",
    change: "Eager",
  },
  yes_word: "Set to Eager",
};

describe("the Eager offer on Needs you", () => {
  it("says it sets What Atlas brings you to Eager, and its yes is the one change", async () => {
    const { card, user, engine } = await onApprovals(EAGER);

    expect(keysOf(card)).toEqual(["Not now", "Set to Eager"]);
    expect(card).toHaveTextContent("Sets What Atlas brings you");
    expect(card).toHaveTextContent("Eager");
    expect(card).toHaveTextContent(
      "Nothing changes until you press it. Your Preference leaves, since the level says it.",
    );
    await user.click(within(card).getByRole("button", { name: "Set to Eager" }));
    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("approve"));
  });
});

/** An email draft waiting on Needs you. */
const DRAFT: ApprovalCard = {
  ...HELD,
  id: "card-email",
  kind: "email.send",
  summary: "Email to sam@globex.com: Pricing for Q4",
  heading: undefined,
  tool_action: null,
  yes_word: "Send",
  no_word: undefined,
  always_allow: false,
  email: {
    to: ["sam@globex.com"],
    cc: [],
    bcc: [],
    subject: "Re: Pricing for Q4",
    body: "Hi Sam,\n\nThursday at 2 works.",
    thread_id: "t-pricing",
  },
};

describe("three keys, then More (FIX-SPEC-R5 R4)", () => {
  it("an email draft: Not now, Discard, Send; More holds Save draft, which still saves it", async () => {
    const { card, user, engine } = await onApprovals(DRAFT);

    expect(keysOf(card).slice(-4)).toEqual(["More", "Not now", "Discard", "Send"]);
    // The decline is quieter than Not now beside it (R26): the third ink at rest.
    expect(within(card).getByRole("button", { name: "Discard" })).toHaveClass("btn-decline");
    expect(within(card).getByRole("button", { name: "Not now" })).not.toHaveClass("btn-decline");
    expect(await moreItems(user, card)).toEqual(["Save draft"]);
    await pickMore(user, card, "Save draft");
    await waitFor(() => expect(engine.decisions.at(-1)?.decision).toBe("save_draft"));
  });

  it("a card with three keys or fewer has no More", async () => {
    const { card } = await onApprovals(ALLOW_ONLY);

    expect(keysOf(card)).toEqual(["Not now", "Deny", "Allow"]);
  });

  it("a chat's card keeps its keys and no More", async () => {
    const { card } = await inChat({ ...DRAFT, place: "chat" });

    expect(keysOf(card)).not.toContain("More");
    expect(keysOf(card)).toContain("Save draft");
  });

  it("the main key is the one [data-main-key], last of the foot's keys", async () => {
    const { card } = await onApprovals(DRAFT);

    const main = card.querySelectorAll("[data-main-key]");
    expect(main).toHaveLength(1);
    expect(within(card).getAllByRole("button").at(-1)).toBe(main[0]);
  });
});

describe("a held card that failed with a long reason", () => {
  it("has one Details, holding the rest of its reason and the call it held", async () => {
    const rest = "Once they install it, the job can start.";
    const failed: ApprovalCard = {
      ...ALLOW_ONLY,
      status: "failed",
      stuck: true,
      stopped_on: "This didn't go through, and nothing changed.",
      problem: `git isn't installed on this computer, so the job didn't start: Atlas works in the repository with your own git. ${rest}`,
    };

    const { card, user } = await inChat(failed);
    const details = within(card).getAllByRole("button", { name: "Details" });
    expect(details).toHaveLength(1);
    await user.click(details[0] as HTMLElement);

    expect(card).toHaveTextContent(rest);
    expect(card).toHaveTextContent("Acme needs SSO before signing");
  });
});
