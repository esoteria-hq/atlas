// Closing Home's stopping card puts focus on its row from React's commit, never from an animation
// frame.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { WAITING } from "../../preview/world-cards";

const EMAIL = (() => {
  const email = WAITING.find((card) => card.kind === "email.send");
  if (!email) throw new Error("The preview world has an email draft");
  return email;
})();

function windowOf(height: number) {
  vi.stubGlobal("matchMedia", (query: string) => {
    const max = /max-height: (\d+)px/.exec(query);
    return {
      matches: max ? height <= Number(max[1]) : false,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    };
  });
}

afterEach(() => vi.unstubAllGlobals());

it("puts focus on the opened card, then back on its row after Escape, on a short Home", async () => {
  windowOf(560);
  const frames = () => vi.stubGlobal("requestAnimationFrame", () => 0);
  const engine = new FakeEngine();
  for (let i = 0; i < 2; i++) {
    const card = {
      ...structuredClone(EMAIL),
      id: `card-${i}`,
      proposed_at: Date.now() / 1000 - 600 - i * 60,
      status: "failed" as const,
      lifecycle: {
        status: "failed" as const,
        problem: "Gmail said the address bounced.",
        stuck: true,
      },
      summary: `Email to sam${i}@globex.com: Pricing ${i}`,
    };
    engine.cards.set(card.id, card);
  }
  const { user } = await openMainWindow({ engine });
  const held = await screen.findByRole("region", { name: "Stopping Atlas" });
  const [row] = await within(held).findAllByRole("button", { name: /^Email to sam0/ });
  frames();
  act(() => row?.focus());
  await user.keyboard("{Enter}");
  const card = await within(held).findByRole("region", { name: /^Email to sam0@globex.com/ });
  await waitFor(() => expect(card.contains(document.activeElement)).toBe(true));
  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(document.activeElement).toBe(
      within(held).getByRole("button", { name: /^Email to sam0/ }),
    ),
  );
  expect(document.activeElement).not.toBe(document.body);
});

it("keeps the rows above and below Home's stopping card the same rows as it opens and closes", async () => {
  windowOf(560);
  const engine = new FakeEngine();
  for (let i = 0; i < 3; i++) {
    const card = {
      ...structuredClone(EMAIL),
      id: `card-${i}`,
      proposed_at: Date.now() / 1000 - 600 - i * 60,
      status: "failed" as const,
      lifecycle: {
        status: "failed" as const,
        problem: "Gmail said the address bounced.",
        stuck: true,
      },
      summary: `Email to sam${i}@globex.com: Pricing ${i}`,
    };
    engine.cards.set(card.id, card);
  }
  const { user } = await openMainWindow({ engine });
  const held = await screen.findByRole("region", { name: "Stopping Atlas" });
  const rowFor = (i: number) =>
    within(held).getByRole("button", { name: new RegExp(`^Email to sam${i}@`) });
  await waitFor(() => expect(rowFor(2)).toBeInTheDocument());
  const above = rowFor(0);
  const below = rowFor(2);

  await user.click(rowFor(1));
  const card = await within(held).findByRole("region", { name: /^Email to sam1@globex.com/ });
  expect(rowFor(0)).toBe(above);
  expect(rowFor(2)).toBe(below);

  await user.keyboard("{Escape}");
  await waitFor(() => expect(card).not.toBeInTheDocument());
  expect(rowFor(0)).toBe(above);
  expect(rowFor(2)).toBe(below);
});
