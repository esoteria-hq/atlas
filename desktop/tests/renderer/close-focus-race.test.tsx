// D-b1 (VERIFY-R5b; Rule C.5): closing Home's stopping card at 840x560 sometimes left focus on
// nothing. The cause: the list put focus back on the row from the next animation frame, and when
// that frame came before React had drawn the row (a loaded window, a short Home's longer render),
// there was no row yet to focus, nothing tried again, and the card holding focus was removed.
// Here no frame ever finds what it looks for (as on the bad tries, where it came too early): focus
// must still land on the card on open and back on its row on close, from React's own commit.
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

/** A window `height` px tall, as `matchMedia` answers for it. */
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
  // The frame that came before React committed what the open or close set found nothing: here no
  // frame comes at all once the window is up.
  const frames = () => vi.stubGlobal("requestAnimationFrame", () => 0);
  const engine = new FakeEngine();
  for (let i = 0; i < 2; i++) {
    const card = {
      ...structuredClone(EMAIL),
      id: `card-${i}`,
      proposed_at: Date.now() / 1000 - 600 - i * 60,
      status: "failed" as const,
      problem: "Gmail said the address bounced.",
      stuck: true,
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
