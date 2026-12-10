// An open chat shows its work area in the header and lets the user change it or open that area.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { engineWith, open } from "./work-fixtures";

it("shows the chat's work area in the header, changes it, and opens the area page", async () => {
  const engine = engineWith();
  engine.stored.startedFrom("chat-cash", "sales");
  engine.stored.store("chat-cash", "rep", "Q4 cash review");
  engine.title("chat-cash", "Q4 cash review");

  const { user } = await open(engine, "Sales");
  const rail = screen.getByRole("navigation", { name: "Atlas" });
  await user.click(await within(rail).findByRole("button", { name: "Q4 cash review" }));

  const picker = await screen.findByRole("button", { name: "Work area: Sales" });
  await user.click(picker);
  expect(screen.getByRole("menuitemradio", { name: "Sales" })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  expect(screen.getByRole("menuitem", { name: "Open Sales" })).toBeVisible();

  await user.click(screen.getByRole("menuitemradio", { name: "Finance" }));
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "session.set_area")).toHaveLength(1),
  );
  expect(engine.requests.find((r) => r.method === "session.set_area")?.params).toMatchObject({
    session_id: "chat-cash",
    area: "finance",
  });

  const updated = await screen.findByRole("button", { name: "Work area: Finance" });
  await user.click(updated);
  await user.click(screen.getByRole("menuitem", { name: "Open Finance" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Finance" })).toBeVisible();
});

it("lets an untagged chat be filed into a work area from the chat header", async () => {
  const engine = engineWith();
  engine.stored.store("chat-ops", "rep", "Vendor contract review");
  engine.title("chat-ops", "Vendor contract review");

  const { user } = await open(engine, "Work");
  const rail = screen.getByRole("navigation", { name: "Atlas" });
  await user.click(await within(rail).findByRole("button", { name: "Vendor contract review" }));

  const picker = await screen.findByRole("button", { name: "Work area" });
  expect(picker).toHaveTextContent("Add to Work");
  await user.click(picker);
  expect(screen.getByRole("menuitemradio", { name: "No area" })).toHaveAttribute(
    "aria-checked",
    "true",
  );
  expect(screen.queryByRole("menuitem", { name: /^Open / })).toBeNull();

  await user.click(screen.getByRole("menuitemradio", { name: "Operations" }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Work area: Operations" })).toBeVisible(),
  );
});
