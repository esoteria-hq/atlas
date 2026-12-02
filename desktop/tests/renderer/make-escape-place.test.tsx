// Escape from an opened piece (VERIFY-R6 F6, S13): back on the gallery with focus on the tile and
// main's scroll where it was, even when the tile is out of view there and taking focus moves it.
import { screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";

it("keeps the gallery's scroll place after focus lands on the tile", async () => {
  const engine = new FakeEngine();
  for (let i = 0; i < 9; i += 1) publish(engine, { name: `P${i}.png` });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(9));
  const main = screen.getByRole("main");
  // jsdom draws no layout: main's scroll is kept by hand, and a focus on a tile moves it as the
  // browser does when a focused tile is out of view.
  let top = 0;
  Object.defineProperty(main, "scrollTop", {
    get: () => top,
    set: (value: number) => (top = value),
    configurable: true,
  });
  const tile = tiles()[7] as HTMLElement;
  await user.click(tile);
  top = 0;
  // From here a tile taking focus moves the gallery, as an out-of-view tile does in the browser.
  document.addEventListener(
    "focusin",
    (event) => {
      if (event.target instanceof HTMLElement && event.target.dataset["piece"]) top = 119.5;
    },
    true,
  );
  await user.keyboard("{Escape}");
  await waitFor(() =>
    expect(document.activeElement?.getAttribute("data-piece")).toBe(
      tile.getAttribute("data-piece"),
    ),
  );
  await new Promise<void>((done) =>
    requestAnimationFrame(() => requestAnimationFrame(() => done())),
  );
  expect(top).toBe(0);
});
