// Home draws no orb of its own: the one every page shares stands in the top bar, in one size.
import { screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const orbs = () => [...document.querySelectorAll<HTMLCanvasElement>("canvas")];

it("shows one orb, the same one, as the user goes from page to page", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  const orb = document.querySelector("[data-page-orb] canvas");
  expect(orb).toHaveStyle({ width: "30px" });
  for (const page of ["People", "Plugins", "Work", "Home"]) {
    await railTo(user, page);
    expect(orbs()).toEqual([orb]);
  }
});

it("opens Search or ask when pressed", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  await user.click(screen.getByRole("button", { name: /^Atlas, / }));
  expect(await screen.findByRole("combobox")).toBeInTheDocument();
});

it("on first run too, the page's orb is the only one", async () => {
  const engine = new FakeEngine();
  engine.discovery = {
    state: "waiting",
    started_at: null,
    window_after: null,
    first_card_at: null,
    target_at: null,
    findings: [],
    accounts: [],
  };
  await openMainWindow({ engine });
  await screen.findByText("Connect your email and Atlas starts looking.");
  const main = screen.getByRole("main");
  await waitFor(() => expect(main.querySelector("[data-first-run]")).not.toBeNull());
  expect(main.querySelector("canvas")).toBeNull();
  expect(orbs()).toHaveLength(1);
});
