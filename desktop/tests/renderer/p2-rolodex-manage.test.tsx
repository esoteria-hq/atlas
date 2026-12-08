// P2-C4: Manually adding a person/company and merging duplicates in the Rolodex UI.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

it("creates a person via the manual Add drawer and merges a duplicate from a person page", async () => {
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
  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "people/priya-s.md",
        name: "Priya S.",
        emails: ["priya@gmail.com"],
        relationship: "client",
      }),
      { handles: ["priya@gmail.com"] },
    ),
  );

  const { user } = await openMainWindow({ engine });
  await railTo(user, "Rolodex");

  await user.click(await screen.findByRole("button", { name: "Add someone" }));
  const addDrawer = await screen.findByRole("dialog", { name: "Add to Rolodex" });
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

  // Now open Priya Shah and merge Priya S. into her.
  await railTo(user, "Rolodex");
  await user.click(await screen.findByRole("button", { name: /Priya Shah/ }));
  await user.click(await screen.findByRole("button", { name: "Merge" }));
  const mergeDrawer = await screen.findByRole("dialog", { name: "Merge into Priya Shah" });
  await user.click(await within(mergeDrawer).findByRole("option", { name: /Priya S\./ }));
  await user.click(within(mergeDrawer).getByRole("button", { name: "Merge pages" }));

  await waitFor(() =>
    expect(engine.requests).toContainEqual(
      expect.objectContaining({
        method: "rolodex.merge",
        params: { keep_path: "people/priya-shah.md", merge_path: "people/priya-s.md" },
      }),
    ),
  );
});
