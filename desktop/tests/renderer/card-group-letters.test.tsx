// An open letter's chip shown only where it differs from the head's (R190), and a card returned
// after its yes failed never drawn inside a group (Q-R9).
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { cardGroups } from "../../src/renderer/api/card-groups";
import { worthOf } from "../../src/renderer/api/worth";
import { sameChip } from "../../src/renderer/app/approvals/CategoryTag";
import { waitingPart } from "../../src/renderer/store/approvals";
import { $heard, $inView, $target } from "../../src/renderer/store/voice";
import { FOLLOW_UPS, NOW, followUp, openNeeds } from "./fake-follow-ups";

afterEach(() => {
  $target.set(null);
  $inView.set(null);
  $heard.set({});
});

// R190 (WALK-R5-3; FIX-SPEC-QUEUE Q1, Q-R11): an open letter's line carries its chip only when it
// differs from the chip on the group's head, decided on what the two would print (the amount as
// drawn, the book and the mark). The head's chip never moves or hides.
describe("an open letter's chip (R190)", () => {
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

  // Both reach one deal, which the head's total counts once, so it equals the letter's figure.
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

  it("prints both when the letter's figure differs, the letter's on its line left of Close", async () => {
    const { group, line, header } = await openLetter(
      priced(PRIYA, 2_250_000, "Email Priya Rao"),
      priced(SAM, 900_000, "Email Sam Lee"),
      /Email Sam Lee/,
    );
    expect(count(header, "$31,500")).toBe(1);
    expect(count(group, "$31,500")).toBe(1);
    expect(count(group, "$9,000")).toBe(1);
    expect(line).toHaveTextContent(/Email Sam Lee.*\$9,000.*Close$/);
  });

  it("says Answer once when the head and the letter are both an Answer", async () => {
    const { group, header } = await openLetter(
      { ...PRIYA, heading: "Email Priya Rao" },
      { ...SAM, heading: "Email Sam Lee" },
      /Email Sam Lee/,
    );
    expect(count(group, "Answer")).toBe(1);
    expect(count(header, "Answer")).toBe(1);
  });

  // The head's total is the one priced letter's figure, so that letter's chip is the head's.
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

  // A letter on its way (sending) leaves Needs you's list, so its state pill is drawn only in a
  // chat, where no chip is; the one test that decides the chip decides the pill's figure too.
  it("decides a letter's chip, and its state pill's figure, on what the two chips print", () => {
    const grow = (cents: number, by: "atlas" | "rep" = "atlas") => {
      const card = priced(SAM, cents, "Email Sam Lee");
      return worthOf({ ...card, value: card.value ? { ...card.value, by } : null });
    };
    const head = { worth: grow(2_250_000), category: "grow" as const };
    expect(sameChip(head, { worth: grow(2_250_000), category: "grow" })).toBe(true);
    expect(sameChip(head, { worth: grow(900_000), category: "grow" })).toBe(false);
    expect(sameChip({ category: "answer" }, { category: "answer" })).toBe(true);
    expect(sameChip({ category: "answer" }, head)).toBe(false);
    expect(sameChip(head, { category: "answer" })).toBe(false);
    // The same amount, but the user's own figure: its mark differs, so it prints.
    expect(sameChip(head, { worth: grow(2_250_000, "rep"), category: "grow" })).toBe(false);
  });
});

// V18 (FIX-SPEC-QUEUE Q3, Q-R9): a card returned after its yes failed is never drawn inside a
// card group; it stands as its own card with its own reminder and its own key.
describe("a card group and a returned card (Q-R9)", () => {
  const returned = (card: ApprovalCard): ApprovalCard =>
    ({ ...card, failed_before: { at: NOW - 600, connection_id: "connection-1" } }) as ApprovalCard;
  const parts = (cards: ApprovalCard[]) => cards.map((card) => waitingPart(card));
  const [priya, sam, dana] = FOLLOW_UPS as [ApprovalCard, ApprovalCard, ApprovalCard];

  it("of three, one returned: the group draws two and the third stands alone", () => {
    const groups = cardGroups(parts([priya, sam, returned(dana)]));
    expect([...groups.values()].map((group) => group.map((part) => part.card.id))).toEqual([
      ["card-priya", "card-sam"],
    ]);
  });

  it("all three returned: no group, three cards", () => {
    expect(cardGroups(parts(FOLLOW_UPS.map(returned))).size).toBe(0);
  });

  it("of two, one returned: no group, two cards", () => {
    expect(cardGroups(parts([priya, returned(sam)])).size).toBe(0);
  });
});
