// D-b8 (VERIFY-R5b; RULINGS-R5-VERDICT, R131 onward, "On the verifier's other readings"): Home's
// line under the greeting says `Nothing needs you right now.` only from a read of what needs the
// user that arrived. While that read has failed, the line says Atlas couldn't read it, and no
// count is drawn anywhere (the D2 family, R117).
import { screen, within } from "@testing-library/react";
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
