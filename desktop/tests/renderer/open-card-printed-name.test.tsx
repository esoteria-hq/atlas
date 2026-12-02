// D-b2 (VERIFY-R5b; R120 one press on): once a card opens, the element holding focus, the card's
// head, is called by the title the card prints, never by the engine's longer summary, which is
// said after it in the card's description.
import { act, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, rowOf } from "./open-main-window";
import { WAITING } from "../../preview/world-cards";

const of = (kind: string) => {
  const card = WAITING.find((each) => each.kind === kind);
  if (!card) throw new Error(`The preview world has a ${kind} card`);
  return structuredClone(card);
};

it("names the opened card by its printed title and describes it by the summary", async () => {
  const invite = {
    ...of("calendar.change"),
    id: "card-invite",
    heading: "Invite Elena Ruiz to Contoso expansion",
  };
  const buy = { ...of("finance.buy"), id: "card-buy", proposed_at: invite.proposed_at - 60 };
  const engine = new FakeEngine();
  for (const card of [invite, buy]) engine.cards.set(card.id, card);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const printed = `${buy.purchase?.item} · ${buy.purchase?.amount.display}`;
  for (const [card, title] of [
    [invite, invite.heading],
    [buy, printed],
  ] as const) {
    const row = screen.queryByRole("button", { name: rowOf(card.heading || card.summary) });
    if (row) {
      act(() => row.focus());
      await user.keyboard("{Enter}");
    } else {
      // Open on arrival: from rest, ArrowDown lands on it.
      act(() => document.querySelector("main")?.focus());
      await user.keyboard("{ArrowDown}");
    }
    const head = await screen.findByRole("region", { name: title });
    await waitFor(() => expect(document.activeElement).toBe(head));
    expect(head).toHaveAccessibleName(title);
    expect(head).toHaveAccessibleDescription(new RegExp(card.summary.replace(/[$.()]/g, "\\$&")));
    expect(screen.getByRole("heading", { name: title })).toBeInTheDocument();
  }
});
