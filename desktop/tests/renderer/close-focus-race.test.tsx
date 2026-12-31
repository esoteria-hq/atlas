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
  const held = await screen.findByRole("region", { name: "Needs you" });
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

it("keeps the leaves beside Home's stopping card the same as it opens and closes", async () => {
  const engine = new FakeEngine();
  engine.cards.set("card-0", {
    ...structuredClone(EMAIL),
    id: "card-0",
    proposed_at: Date.now() / 1000 - 600,
    status: "failed",
    lifecycle: { status: "failed", problem: "Gmail said the address bounced.", stuck: true },
    summary: "Email to sam0@globex.com: Pricing 0",
  });
  const { user } = await openMainWindow({ engine });
  const held = await screen.findByRole("region", { name: "Needs you" });
  const beside = screen.getByRole("button", { name: "Activity" });
  await user.click(await within(held).findByRole("button", { name: /^Email to sam0@/ }));
  const card = await within(held).findByRole("region", { name: /^Email to sam0@globex.com/ });
  expect(screen.getByRole("button", { name: "Activity" })).toBe(beside);
  await user.keyboard("{Escape}");
  await waitFor(() => expect(card).not.toBeInTheDocument());
  expect(within(held).getByRole("button", { name: /^Email to sam0@/ })).toBeVisible();
  expect(screen.getByRole("button", { name: "Activity" })).toBe(beside);
});
