// What needs the user reaches main for the Dock and the menu bar, and a yes or Not now there goes
// at once.
import { act, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { NeedsAct, NeedsSummary } from "../../src/shared/needs-summary";
import { WAITING } from "../../preview/world-cards";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const card = (id: string): ApprovalCard => {
  const found = WAITING.find((each) => each.id === id);
  if (!found) throw new Error(`No card ${id}`);
  return { ...structuredClone(found), status: "pending", lifecycle: { status: "pending" } };
};

async function withMenuBar(cards: ApprovalCard[]) {
  const engine = new FakeEngine();
  for (const each of cards) engine.cards.set(each.id, each);
  const published: NeedsSummary[] = [];
  let fromOutside: ((act: NeedsAct) => void) | null = null;
  await openMainWindow({
    engine,
    bridge: {
      alerts: {
        deviceId: async () => "test-device",
        show: async () => true,
        onOpen: () => () => undefined,
        publishNeeds: (summary) => published.push(summary),
        onNeedsAct: (listener) => {
          fromOutside = listener;
          return () => undefined;
        },
      },
    },
  });
  return {
    engine,
    published,
    press: (pressed: NeedsAct) => act(() => fromOutside?.(pressed)),
  };
}

it("hands main the count and the first lines, an everyday card with its yes and money with none", async () => {
  const { published } = await withMenuBar([card("c-slack"), card("c-buy-link")]);
  await waitFor(() => expect(published.at(-1)?.count).toBe(2));
  const lines = published.at(-1)?.items ?? [];
  expect(lines.find((line) => line.cardId === "c-slack")).toMatchObject({
    kind: "yes",
    yesWord: "Send",
    open: { card: "c-slack" },
  });
  expect(lines.find((line) => line.cardId === "c-buy-link")?.yesWord).toBeNull();
});

it("a card group is one line that opens the group, with no yes, and every card of it placed", async () => {
  const followUp = (id: string, to: string): ApprovalCard => ({
    ...card("c-email"),
    id,
    summary: `Email to ${to}`,
    group: "run-1|email.send|google-1",
  });
  const group = [followUp("c-1", "priya@acme.com"), followUp("c-2", "sam@globex.com")];
  const { published } = await withMenuBar([...group, followUp("c-3", "dana@initech.com")]);
  await waitFor(() => expect(published.at(-1)?.count).toBe(1));
  const summary = published.at(-1);

  expect(summary?.items).toEqual([
    expect.objectContaining({
      title: "3 emails to send",
      cardId: null,
      yesWord: null,
      open: { card: expect.stringMatching(/^c-[123]$/) },
    }),
  ]);
  expect([...(summary?.ringing ?? []), ...(summary?.quiet ?? [])].sort()).toEqual([
    "c-1",
    "c-2",
    "c-3",
  ]);
  expect(summary?.together?.map((ids) => [...ids].sort())).toEqual([["c-1", "c-2", "c-3"]]);
});

it("a yes from the menu bar goes at once, as pressed", async () => {
  const { engine, published, press } = await withMenuBar([card("c-slack"), card("c-email")]);
  await waitFor(() => expect(published.at(-1)?.count).toBe(2));

  press({ cardId: "c-slack", contentRevision: 1, verb: "approve" });

  await waitFor(() =>
    expect(engine.decisions).toMatchObject([
      { approval_id: "c-slack", decision: "approve", by: "pressed" },
    ]),
  );
});

it("an old notification cannot decide a newer card revision", async () => {
  const original = { ...card("c-slack"), content_revision: 1, state_revision: 1 };
  const { engine, published, press } = await withMenuBar([original]);
  await waitFor(() => expect(published.at(-1)?.count).toBe(1));
  const next = { ...original, content_revision: 2, state_revision: 2, summary: "New commitment" };
  await act(async () => engine.waiting(next));
  await waitFor(() => expect(published.at(-1)?.items[0]?.title).toBe("New commitment"));

  press({ cardId: original.id, contentRevision: 1, verb: "approve" });

  await waitFor(() =>
    expect(document.body).toHaveTextContent("Review the updated card in Needs you"),
  );
  expect(engine.decisions).toEqual([]);
  expect(engine.cards.get(original.id)?.status).toBe("pending");
});

it("a yes from outside on a card only a click approves decides nothing", async () => {
  const money = card("c-buy-link");
  expect(money.click_only).toBe(true);
  const { engine, published, press } = await withMenuBar([money]);
  await waitFor(() => expect(published.at(-1)?.count).toBe(1));

  press({ cardId: money.id, contentRevision: money.content_revision ?? 1, verb: "approve" });

  await waitFor(() =>
    expect(document.body).toHaveTextContent("Review the updated card in Needs you"),
  );
  expect(engine.decisions).toEqual([]);
  expect(engine.cards.get(money.id)?.status).toBe("pending");
});
