// P2-C4: Manually adding a person/company and merging duplicates in the Rolodex UI.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

it("creates a person via the manual Add drawer and keeps the person header focused on Page history", async () => {
  const engine = new FakeEngine();
  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "people/priya-shah.md",
        name: "Priya Shah",
        emails: ["priya@northwind.io"],
        relationship: "client",
      }),
      { handles: ["priya@northwind.io"] },
    ),
  );

  const { user } = await openMainWindow({ engine });
  await railTo(user, "People");

  await user.click(await screen.findByRole("button", { name: "Add someone" }));
  const addDrawer = await screen.findByRole("dialog", { name: "Add to People" });
  await user.type(within(addDrawer).getByLabelText("Name"), "Maya Lin");
  await user.type(within(addDrawer).getByLabelText("Email or phone"), "maya@acme.com");
  await user.click(within(addDrawer).getByRole("button", { name: "Add person" }));

  await waitFor(() =>
    expect(engine.requests).toContainEqual(
      expect.objectContaining({
        method: "rolodex.create",
        params: expect.objectContaining({
          kind: "person",
          name: "Maya Lin",
          handles: ["maya@acme.com"],
        }),
      }),
    ),
  );

  await railTo(user, "People");
  await user.click(await screen.findByRole("button", { name: /Priya Shah/ }));
  expect(await screen.findByRole("button", { name: "Page history" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Merge" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Draft a check-in" })).toBeNull();
});
