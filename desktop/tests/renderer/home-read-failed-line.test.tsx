// D-b8 (VERIFY-R5b; RULINGS-R5-VERDICT, R131 onward, "On the verifier's other readings"): Home's
// line under the greeting says `Nothing needs you right now.` only from a read of what needs the
// user that arrived. While that read has failed, the line says it couldn't read it, in the pages'
// own shape (`Atlas couldn't read … Nothing was changed.` with `Try again`), and no count is drawn
// anywhere (the D2 family, R117). Try again reads again and the day's own line comes back.
import { act, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { WAITING } from "../../preview/world-cards";

const NOTHING = "Nothing needs you right now.";

it("never says nothing needs you when the read of what needs you failed", async () => {
  const engine = new FakeEngine();
  for (const [i, card] of WAITING.slice(0, 3).entries())
    engine.cards.set(`card-${i}`, { ...structuredClone(card), id: `card-${i}` });
  for (const method of ["execution.list", "approval.list"] as const)
    engine.handlers[method] = (_params, { refuse }) =>
      refuse({ code: -32603, message: "Temporary read failure." });
  await openMainWindow({ engine });
  const greeting = await screen.findByRole("heading", { level: 1 });
  await eventually(() => expect(greeting.textContent).not.toBe(""));
  // The day's line follows the head row the greeting shares with the orb (A-R19).
  const line = greeting.parentElement?.nextElementSibling as HTMLElement;
  await eventually(() => expect(line).toHaveTextContent("Atlas couldn't read what needs you."));
  expect(document.body.textContent).not.toContain(NOTHING);
  const rail = screen.getByRole("navigation", { name: "Atlas" });
  expect(within(rail).getByRole("button", { name: /^Needs you/ })).toHaveAccessibleName(
    "Needs you",
  );
});

it("a failed day read says so in the pages' shape, and Try again draws the day's own line", async () => {
  const engine = new FakeEngine();
  for (const [i, card] of WAITING.slice(0, 3).entries())
    engine.cards.set(`card-${i}`, { ...structuredClone(card), id: `card-${i}` });
  const list = engine.handlers["approval.list"];
  let failing = true;
  engine.handlers["approval.list"] = (params, exchange) =>
    failing
      ? exchange.refuse({ code: -32603, message: "Temporary read failure." })
      : list(params, exchange);
  const { user } = await openMainWindow({ engine });
  const greeting = await screen.findByRole("heading", { level: 1 });
  // The line under the head row, re-read after each draw: the failure line and the day's own are
  // different elements.
  const dayLine = () => greeting.parentElement?.nextElementSibling as HTMLElement;
  await eventually(() =>
    expect(dayLine()).toHaveTextContent("Atlas couldn't read what needs you. Nothing was changed."),
  );
  const retry = within(dayLine()).getByRole("button", { name: "Try again" });
  failing = false;
  await user.click(retry);
  await eventually(() =>
    expect(dayLine()).toHaveTextContent("Atlas is waiting on your yes for 3 things."),
  );
});

it("greys Try again while the read it started is in flight", async () => {
  const engine = new FakeEngine();
  for (const [i, card] of WAITING.slice(0, 3).entries())
    engine.cards.set(`card-${i}`, { ...structuredClone(card), id: `card-${i}` });
  const list = engine.handlers["approval.list"];
  let mode: "refuse" | "hold" = "refuse";
  let release: (() => void) | undefined;
  engine.handlers["approval.list"] = (params, exchange) => {
    if (mode === "refuse")
      return exchange.refuse({ code: -32603, message: "Temporary read failure." });
    list(params, {
      ...exchange,
      answer: (snapshot) => {
        release = () => exchange.answer(snapshot);
      },
    });
  };
  const { user } = await openMainWindow({ engine });
  const greeting = await screen.findByRole("heading", { level: 1 });
  const dayLine = () => greeting.parentElement?.nextElementSibling as HTMLElement;
  await eventually(() => expect(dayLine()).toHaveTextContent("Nothing was changed."));
  mode = "hold";
  await user.click(within(dayLine()).getByRole("button", { name: "Try again" }));
  await eventually(() =>
    expect(within(dayLine()).getByRole("button", { name: "Try again" })).toBeDisabled(),
  );
  await act(async () => release?.());
});

it("still says the empty line once both reads arrived empty", async () => {
  const engine = new FakeEngine();
  await openMainWindow({ engine });
  const greeting = await screen.findByRole("heading", { level: 1 });
  await eventually(() =>
    expect(greeting.parentElement?.nextElementSibling).toHaveTextContent(
      "Atlas hasn't found anything yet today.",
    ),
  );
});
