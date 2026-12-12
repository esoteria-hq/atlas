// Changing a chat's work area from its rail menu sends `session.set_area` and updates the list.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { engineWith, open } from "./work-fixtures";

it("moves a chat to a chosen work area and clears it back to None from the rail menu", async () => {
  const engine = engineWith();
  engine.stored.startedFrom("chat-q4", "sales");
  engine.stored.store("chat-q4", "rep", "Q4 cash review");
  engine.title("chat-q4", "Q4 cash review");

  const { user } = await open(engine, "Sales");
  const chatRow = await within(screen.getByRole("navigation", { name: "Atlas" })).findByRole(
    "button",
    { name: "Q4 cash review" },
  );

  await user.pointer({ target: chatRow, keys: "[MouseRight]" });
  await screen.findByRole("menuitem", { name: "Rename" });
  expect(screen.getByRole("menuitemradio", { name: "Sales" })).toHaveAttribute(
    "aria-checked",
    "true",
  );

  await user.click(screen.getByRole("menuitemradio", { name: "Finance" }));
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "session.set_area")).toHaveLength(1),
  );
  expect(engine.requests.find((r) => r.method === "session.set_area")?.params).toMatchObject({
    session_id: "chat-q4",
    area: "finance",
  });

  await user.pointer({ target: chatRow, keys: "[MouseRight]" });
  await screen.findByRole("menuitem", { name: "Rename" });
  expect(screen.getByRole("menuitemradio", { name: "Finance" })).toHaveAttribute(
    "aria-checked",
    "true",
  );

  await user.click(screen.getByRole("menuitemradio", { name: "No area" }));
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "session.set_area")).toHaveLength(2),
  );
  const second = engine.requests.filter((r) => r.method === "session.set_area")[1];
  expect(second?.params).toMatchObject({ session_id: "chat-q4", area: null });
});

it("does not show a work area picker under the open chat heading", async () => {
  const engine = engineWith();
  engine.stored.startedFrom("chat-ops", "operations");
  engine.stored.store("chat-ops", "rep", "Vendor contract review");
  engine.title("chat-ops", "Vendor contract review");
  engine.stored.store("chat-plain", "rep", "Why Spotify failed");
  engine.title("chat-plain", "Why Spotify failed");

  const { user } = await open(engine, "Operations");
  const rail = screen.getByRole("navigation", { name: "Atlas" });

  await user.click(await within(rail).findByRole("button", { name: "Vendor contract review" }));
  await screen.findByRole("heading", { level: 1, name: "Vendor contract review" });
  expect(screen.queryByRole("button", { name: /^Work area/ })).toBeNull();
  expect(screen.queryByText("Add to Work")).toBeNull();

  await user.click(await within(rail).findByRole("button", { name: "Why Spotify failed" }));
  await screen.findByRole("heading", { level: 1, name: "Why Spotify failed" });
  expect(screen.queryByRole("button", { name: /^Work area/ })).toBeNull();
  expect(screen.queryByText("Add to Work")).toBeNull();
});
