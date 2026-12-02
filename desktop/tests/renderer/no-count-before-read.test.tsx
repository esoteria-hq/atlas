// R117 (RULINGS-R5-VERDICT, D2): a count is drawn only once the read it counts has answered.
// Until then Home's Stopping label says `All` with no number, the rail's Needs you has no badge,
// and the rail's Chats show their place, never an empty list; then the true number, once.
import { act, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { atlasWork } from "./fake-atlas-work";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { WAITING } from "../../preview/world-cards";

it("draws no count until the approval list has answered, then the true number once", async () => {
  const engine = new FakeEngine();
  // One stuck work (it stops Atlas) is known first; two cards wait on the late list.
  atlasWork(
    engine,
    "paused-work",
    {
      title: "Main still red",
      needs_you: true,
      stuck_reason: "Atlas couldn't read why main is failing.",
      stuck_fix: "try_again",
    },
    { status: "waiting", wait_reason: "try-again" },
  );
  for (const [i, card] of WAITING.slice(0, 2).entries())
    engine.cards.set(`card-${i}`, { ...structuredClone(card), id: `card-${i}` });
  const list = engine.handlers["approval.list"];
  const late: (() => void)[] = [];
  engine.handlers["approval.list"] = (params, exchange) =>
    list(params, { ...exchange, answer: (answer) => late.push(() => exchange.answer(answer)) });
  engine.handlers["session.list"] = (_params, exchange) => {
    late.push(() => exchange.answer({ sessions: [] }));
  };
  await openMainWindow({ engine, served: { meetings: "engine" } });
  const stopping = await screen.findByRole("region", { name: "Stopping Atlas" });
  await eventually(() => expect(late.length).toBeGreaterThan(1));
  const all = within(stopping).getByRole("button", { name: /^All/ });
  expect(all).toHaveAccessibleName("All");
  const rail = screen.getByRole("navigation", { name: "Atlas" });
  expect(within(rail).getByRole("button", { name: /^Needs you/ })).toHaveAccessibleName(
    "Needs you",
  );
  expect(rail.querySelector("[data-chats-reading]")).not.toBeNull();
  await act(async () => {
    for (const answer of late.splice(0)) answer();
  });
  await eventually(() => expect(all).toHaveAccessibleName(/^All \d+$/));
  expect(all.textContent).not.toBe("All 1");
  expect(rail.querySelector("[data-chats-reading]")).toBeNull();
});
