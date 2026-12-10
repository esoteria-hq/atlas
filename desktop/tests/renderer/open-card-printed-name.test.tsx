// Once a card opens, its focused head is called by the title the card prints.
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
  if (buy.body.kind !== "finance.buy") throw new Error("The preview world has a finance.buy card");
  const printed = `${buy.body.purchase.item} · ${buy.body.purchase.amount.display}`;
  for (const [card, title] of [
    [invite, invite.heading],
    [buy, printed],
  ] as const) {
    const row = screen.queryByRole("button", { name: rowOf(card.heading || card.summary) });
    if (row) {
      act(() => row.focus());
      await user.keyboard("{Enter}");
    } else {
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
