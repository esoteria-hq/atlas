// Your look on Make (FIX-SPEC-R6 S15): with no brand read the row claims nothing and Teach puts the
// ask's start in the box, sending nothing; with a kit (needs Vivek: V35, from a typed fixture) the
// row shows its palette as squares, never circles, and no book's colour, and opens in place.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { type BrandKit, YourLook } from "../../src/renderer/app/make/YourLook";
import { FakeEngine } from "./fake-engine";
import { makeBox, openMake, publish } from "./make-world";

const KIT: BrandKit = {
  palette: ["#121117", "#2a5cff", "#f3f2f4", "#ff7a00", "#00a37a", "#7b2cbf", "#999999"],
  type: ["Satoshi"],
  logos: [],
  learned_from: "acme.com",
  updated_at: 1,
};

it("is the last thing on Make, and Teach fills the box without sending", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  const { user } = await openMake(engine);
  const look = await screen.findByRole("region", { name: "Your look" });
  expect(within(look).getByText("Teach Atlas your look")).toBeVisible();
  const main = document.querySelector("main") as HTMLElement;
  const regions = main.querySelectorAll("section[aria-labelledby], section[aria-label]");
  expect(regions[regions.length - 1]).toBe(look);
  await user.click(within(look).getByRole("button", { name: "Teach" }));
  await waitFor(() => expect(document.activeElement).toBe(makeBox()));
  expect(makeBox()).toHaveValue("Learn our brand from ");
  expect(screen.getByRole("button", { name: "What to make: Anything" })).toBeVisible();
  expect(engine.calls).not.toContain("prompt.submit");
});

it("shows a served kit as squares of its first six colours, then opens it in place", async () => {
  const onTeach = vi.fn();
  render(<YourLook kit={KIT} onTeach={onTeach} disabled={false} />);
  const swatches = [...document.querySelectorAll<HTMLElement>("[data-swatch]")];
  expect(swatches).toHaveLength(6);
  for (const swatch of swatches) {
    expect(swatch.className).toContain("rounded-[4px]");
    expect(swatch.className).not.toMatch(/rounded-full|grow|save/);
  }
  expect(screen.getByText("Learned from acme.com")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: /Satoshi/ }));
  expect(screen.getByText("#2a5cff")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Teach Atlas again" }));
  expect(onTeach).toHaveBeenCalledOnce();
});

it("claims nothing with no kit", () => {
  render(<YourLook kit={null} onTeach={() => undefined} disabled={false} />);
  expect(screen.getByText("Teach Atlas your look")).toBeVisible();
  expect(document.querySelector("[data-swatch]")).toBeNull();
});
