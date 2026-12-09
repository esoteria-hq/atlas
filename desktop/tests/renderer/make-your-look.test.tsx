// Your look on Make: a header trigger that opens the brand kit popover.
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

it("sits in Make's header, opens the popover, and Teach fills the box without sending", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  const { user } = await openMake(engine);
  await user.click(screen.getByRole("button", { name: "Your look" }));
  const look = await screen.findByRole("region", { name: "Your look" });
  expect(within(look).getByText("Teach Atlas your look")).toBeVisible();
  await user.click(within(look).getByRole("button", { name: "Teach" }));
  await waitFor(() => expect(document.activeElement).toBe(makeBox()));
  expect(makeBox()).toHaveValue("Learn our brand from ");
  expect(screen.getByRole("button", { name: "What to make: Anything" })).toBeVisible();
  expect(engine.calls).not.toContain("prompt.submit");
});

it("shows compact swatches on the header trigger and opens the full kit in its popover", async () => {
  const onTeach = vi.fn();
  render(<YourLook kit={KIT} onTeach={onTeach} disabled={false} />);
  const trigger = screen.getByRole("button", { name: "Your look" });
  expect(trigger.querySelectorAll("[data-swatch]")).toHaveLength(3);
  await userEvent.click(trigger);
  const pop = screen.getByRole("region", { name: "Your look" });
  const swatches = [...pop.querySelectorAll<HTMLElement>("[data-swatch]")];
  expect(swatches).toHaveLength(6);
  for (const swatch of swatches) {
    expect(swatch.className).toContain("rounded-[4px]");
    expect(swatch.className).not.toMatch(/rounded-full|grow|save/);
  }
  expect(within(pop).getByText("Learned from acme.com")).toBeVisible();
  expect(within(pop).getByText("#2a5cff")).toBeVisible();
  await userEvent.click(within(pop).getByRole("button", { name: "Teach Atlas again" }));
  expect(onTeach).toHaveBeenCalledOnce();
});

it("claims nothing with no kit", async () => {
  render(<YourLook kit={null} onTeach={() => undefined} disabled={false} />);
  await userEvent.click(screen.getByRole("button", { name: "Your look" }));
  expect(screen.getByText("Teach Atlas your look")).toBeVisible();
  expect(document.querySelector("[data-swatch]")).toBeNull();
});
