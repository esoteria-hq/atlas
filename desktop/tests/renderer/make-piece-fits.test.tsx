// An opened piece keeps its primary Download key and top controls immediately visible in the bar.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";

it("places Download, Details, Say what to change, and Close in the top studio bar", async () => {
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
  expect(within(bar).getByRole("button", { name: "Say what to change" })).toBeVisible();
  expect(bar.querySelector("[data-main-key]")).toHaveTextContent("Download");
  expect(within(bar).getByRole("button", { name: "Close" })).toBeVisible();
  await user.click(within(bar).getByRole("button", { name: "Say what to change" }));
  expect(
    screen.getByLabelText("Say what to change", { selector: "[data-card-say]" }),
  ).toHaveTextContent(/and say it$/);
});
