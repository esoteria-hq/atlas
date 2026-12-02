// Rule B (RULINGS-R5-VERDICT R114): Escape closes the topmost open thing, wherever focus is; with
// nothing open it follows the page's crumb or does nothing. It never walks history (D6, W2).
import { act, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { WAITING } from "../../preview/world-cards";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, settingsTo } from "./open-main-window";

const cards = () => {
  const engine = new FakeEngine();
  for (const [i, kind] of (["calendar.change", "email.send"] as const).entries()) {
    const card = WAITING.find((one) => one.kind === kind);
    if (!card) throw new Error(`The preview world has a ${kind}`);
    engine.cards.set(`card-${i}`, {
      ...structuredClone(card),
      id: `card-${i}`,
      summary: `${kind === "email.send" ? "Email to sam@globex.com" : "Invite priya@acme.com"}: ${i}`,
      proposed_at: Date.now() / 1000 - 600 + i,
    });
  }
  return engine;
};

const heading = () => document.querySelector("main h1")?.textContent;

it("with nothing open on a rail page, Escape stays on the page, never going back a page", async () => {
  const { user } = await openMainWindow({ engine: cards() });
  await railTo(user, "Calendar");
  await railTo(user, "Rolodex");
  const here = heading();
  act(() => (document.activeElement as HTMLElement | null)?.blur());
  await user.keyboard("{Escape}");
  await user.keyboard("{Escape}");
  expect(heading()).toBe(here);
  expect(
    document.querySelector('nav[aria-label="Atlas"] [aria-current="page"]'),
  ).toHaveAccessibleName(/^Rolodex/);
});

it("one Escape closes an open card with focus on a rail row, and the page stays", async () => {
  const { user } = await openMainWindow({ engine: cards() });
  await railTo(user, "Calendar");
  await railTo(user, /^Needs you/);
  const row = await screen.findByRole("button", { name: /^Invite priya/ });
  await user.click(row);
  await screen.findByRole("region", { name: /^Invite priya/ });
  const rail = document.querySelector<HTMLElement>('nav[aria-label="Atlas"] button');
  act(() => rail?.focus());
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("region", { name: /^Invite priya/ })).toBeNull());
  expect(
    document.querySelector('nav[aria-label="Atlas"] [aria-current="page"]'),
  ).toHaveAccessibleName(/^Needs you/);
  await waitFor(() => expect(document.activeElement).toHaveAccessibleName(/^Invite priya/));
});

it("one layer per press: a menu over an open card closes first, the card on the next press", async () => {
  const { user } = await openMainWindow({ engine: cards() });
  await railTo(user, /^Needs you/);
  const card = await screen.findByRole("region", { name: /^Email to sam/ });
  const more = screen.queryAllByRole("button", { name: /^More/ }).find((b) => card.contains(b));
  if (more) {
    await user.click(more);
    await screen.findByRole("menu");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
    expect(screen.getByRole("region", { name: /^Email to sam/ })).toBeInTheDocument();
  }
  act(() => card.focus());
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("region", { name: /^Email to sam/ })).toBeNull());
});

it("with nothing open on a page with a crumb, Escape follows the crumb", async () => {
  const { user } = await openMainWindow({ engine: cards() });
  await railTo(user, "Settings");
  await railTo(user, "Rolodex");
  await settingsTo(user, "Privacy");
  // What Atlas knows sits under Settings: its crumb, not the page before it.
  const door = await waitFor(() => {
    const found = document.querySelector<HTMLElement>('[data-ui-anchor="what-atlas-knows"] button');
    if (!found) throw new Error("no door");
    return found;
  });
  await user.click(door);
  await waitFor(() => expect(heading()).toMatch(/What Atlas knows/));
  act(() => (document.activeElement as HTMLElement | null)?.blur());
  await user.keyboard("{Escape}");
  await waitFor(() => expect(heading()).toMatch(/^Settings/));
  // Settings is in the account row's menu, so the account row is the rail's lit place (ESO-415).
  expect(
    document.querySelector('nav[aria-label="Atlas"] [aria-current="page"]'),
  ).toHaveAccessibleName(/account and settings$/);
});
