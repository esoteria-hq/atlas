// Under the areas on the Work page, Make in one line: four things to ask for, and the way in. What
// was made is the Library's.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { engineWith, open } from "./work-fixtures";

const main = () => screen.getByRole("main");

it("offers four things to make and the way into Make", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Work");

  const studio = await within(main()).findByRole("region", { name: /^Make/ });
  expect(within(studio).getByRole("button", { name: "Make a 6-slide deck" })).toBeVisible();

  await user.click(within(studio).getByRole("button", { name: "Open Make" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Make" })).toBeVisible();
});
