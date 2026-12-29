// An open letter's chip shown only where it differs from the head's; a returned card never in a
// group.
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { cardGroups } from "../../src/renderer/api/card-groups";
import { waitingPart } from "../../src/renderer/store/approvals";
import { $heard, $inView, $target } from "../../src/renderer/store/voice";
import { FOLLOW_UPS, NOW, followUp, openNeeds } from "./fake-follow-ups";

afterEach(() => {
  $target.set(null);
  $inView.set(null);
  $heard.set({});
});

describe("an open letter's chip", () => {
  const priced = (
    card: ApprovalCard,
    cents: number,
    heading: string,
    deal = `deal-${card.id}`,
  ): ApprovalCard => ({
    ...card,
    heading,
    value: {
      deal_id: deal,
      amount_cents: cents,
      currency: "USD",
      book: "grow",
      basis: "Pilot",
      how: "The open deal at Proposal",
      source: null,
      by: "atlas",
    },
  });
  const PRIYA = followUp("card-priya", "priya@acme.com", 1);
  const SAM = followUp("card-sam", "sam@globex.com", 2);
  const count = (within: HTMLElement, words: string) =>
    (within.textContent ?? "").split(words).length - 1;

  async function openLetter(head: ApprovalCard, letter: ApprovalCard, name: RegExp) {
    const page = await openNeeds([head, letter]);
    const group = await screen.findByRole("region", { name: "2 emails to send" });
    const line = within(group).getByRole("button", { name });
    await page.user.click(line);
    await within(line.closest("li") as HTMLElement).findByRole("region");
    const header = group.querySelector("header") as HTMLElement;
    return { group, line, header };
  }

  it("prints a figure the head already shows once, on the head", async () => {
    const { group, line, header } = await openLetter(
      priced(PRIYA, 2_250_000, "Email Priya Rao", "deal-acme"),
      priced(SAM, 2_250_000, "Email Sam Lee", "deal-acme"),
      /Email Sam Lee/,
    );
    expect(count(group, "$22,500")).toBe(1);
    expect(count(header, "$22,500")).toBe(1);
    expect(line).toHaveTextContent(/Email Sam Lee.*Close$/);
    expect(line).not.toHaveTextContent("$22,500");
  });
  it("puts a lone priced letter's figure on the head, once", async () => {
    const { group, line, header } = await openLetter(
      { ...PRIYA, heading: "Email Priya Rao" },
      priced(SAM, 2_250_000, "Email Sam Lee"),
      /Email Sam Lee/,
    );
    expect(count(group, "$22,500")).toBe(1);
    expect(count(header, "$22,500")).toBe(1);
    expect(line).not.toHaveTextContent("$22,500");
  });
});

describe("a card group and a returned card", () => {
  const returned = (card: ApprovalCard): ApprovalCard => ({
    ...card,
    lifecycle: {
      status: "pending",
      failed_before: { at: NOW - 600, connection_id: "connection-1" },
    },
  });
  const parts = (cards: ApprovalCard[]) => cards.map((card) => waitingPart(card));
  const [priya, sam, dana] = FOLLOW_UPS as [ApprovalCard, ApprovalCard, ApprovalCard];

  it("of three, one returned: the group draws two and the third stands alone", () => {
    const groups = cardGroups(parts([priya, sam, returned(dana)]));
    expect([...groups.values()].map((group) => group.map((part) => part.card.id))).toEqual([
      ["card-priya", "card-sam"],
    ]);
  });
});
