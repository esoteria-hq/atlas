// Home draws no orb of its own: the one every page shares stands in the top bar, in one size.
import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

it("opens Search or ask when pressed", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  await user.click(screen.getByRole("button", { name: /^Atlas, / }));
  expect(await screen.findByRole("combobox")).toBeInTheDocument();
});
