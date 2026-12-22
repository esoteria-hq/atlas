// An opened piece keeps its primary Download key and top controls immediately visible in the bar.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";

it("places Download, Copy, Details and Close in the top bar, and the box that changes a picture under it", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Wide demo.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  const bar = await waitFor(() => {
    const el = document.querySelector<HTMLElement>("[data-piece-bar]");
    expect(el).not.toBeNull();
    return el as HTMLElement;
  });
  expect(within(bar).getByRole("button", { name: "Details" })).toBeVisible();
  expect(within(bar).getByRole("button", { name: "Copy" })).toBeVisible();
  expect(bar.querySelector("[data-main-key]")).toHaveTextContent("Download");
  expect(within(bar).getByRole("button", { name: "Close" })).toBeVisible();
  expect(within(bar).queryByRole("button", { name: "Say what to change" })).toBeNull();
  const box = await screen.findByRole("textbox", { name: "Say what to change" });
  expect(document.querySelector("[data-piece-frame]")).toContainElement(box);
});
