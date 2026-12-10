// Each Work area page explains what collects there on day one, and lists chats filed under that
// area.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { engineWith, open } from "./work-fixtures";

const main = () => screen.getByRole("main");

it("shows an area-specific empty guide on day one and hides it once a chat is filed there", async () => {
  const engine = engineWith();
  await open(engine, "Finance");

  expect(
    await within(main()).findByText(
      "Cash forecasts, spend reads, invoice checks, and chats filed under Finance collect here.",
    ),
  ).toBeVisible();
});

it("lists chats filed under this area, excludes other areas, opens a chat on click, and expands past 5", async () => {
  const engine = engineWith();
  for (let i = 1; i <= 6; i++) {
    const id = `chat-fin-${i}`;
    engine.stored.startedFrom(id, "finance");
    engine.stored.store(id, "rep", `Finance question ${i}`);
    engine.title(id, `Finance review ${i}`);
  }
  engine.stored.startedFrom("chat-sales-1", "sales");
  engine.stored.store("chat-sales-1", "rep", "Sales question");
  engine.title("chat-sales-1", "Acme deal review");

  const { user } = await open(engine, "Finance");

  const chatsSection = await within(main()).findByRole("region", { name: /^Chats/ });
  expect(
    within(main()).queryByText(
      "Cash forecasts, spend reads, invoice checks, and chats filed under Finance collect here.",
    ),
  ).toBeNull();
  expect(within(chatsSection).queryByRole("button", { name: "Acme deal review" })).toBeNull();

  // Shows 5 chats first and offers "All 6" to expand.
  expect(within(chatsSection).getAllByRole("button", { name: /^Finance review/ })).toHaveLength(5);
  await user.click(within(chatsSection).getByRole("button", { name: "All 6" }));
  await waitFor(() =>
    expect(within(chatsSection).getAllByRole("button", { name: /^Finance review/ })).toHaveLength(
      6,
    ),
  );

  await user.click(within(chatsSection).getByRole("button", { name: "Finance review 6" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Finance review 6" })).toBeVisible();
});
