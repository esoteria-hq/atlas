// R127 (RULINGS-R5-VERDICT): under 600 px of window height Home's head tightens (a smaller orb,
// less room above the greeting) so that at rest the first stopping row is wholly in view; the
// page's order is unchanged (N5). The live measure is at 840x560; this holds the switch.
import { screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { openMainWindow } from "./open-main-window";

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

const column = async () =>
  (await screen.findByRole("heading", { level: 1 })).closest("[data-home-invitation]");

it("a window under 600 px tall tightens Home's head; 600 px and over keeps it", async () => {
  windowOf(560);
  await openMainWindow();
  expect(await column()).toHaveClass("gap-5", "pt-1");
});

it("keeps the head as it was from 600 px", async () => {
  windowOf(600);
  await openMainWindow();
  expect(await column()).not.toHaveClass("gap-5");
});
