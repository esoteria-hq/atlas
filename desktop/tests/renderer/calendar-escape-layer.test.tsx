// Find a time and the New meeting form are open things on the Calendar, so one Escape closes them
// wherever focus is, as it closes a card or a sheet (ESO-896, Rule B,
// components/open-layer.tsx): a field being edited gives its focus up first and the next press
// closes the layer. Close and Cancel still close them.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 12, 8));
});
afterEach(() => vi.useRealTimers());

async function openFindATime() {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "user", address: "user@example.com", provider: "google" }];
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("region", { name: "Find a time" }));
  return { user, find };
}

it("one Escape closes Find a time, and focus goes back to the key that opened it", async () => {
  const { user } = await openFindATime();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("region", { name: "Find a time" })).toBeNull();
  expect(screen.getByRole("button", { name: "New meeting" })).toHaveFocus();
});

it("one Escape closes it with a free block pressed, focus off the guests field", async () => {
  const { user, find } = await openFindATime();
  const blocks = within(find.getByRole("group", { name: "Free times" })).getAllByRole("button");
  await user.click(blocks[0] as HTMLElement);
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("region", { name: "Find a time" })).toBeNull();
});

it("Escape in the guests field leaves the field first, and the next press closes the layer", async () => {
  const { user, find } = await openFindATime();
  const guests = find.getByRole("textbox", { name: "Guests" });
  await user.click(guests);
  await user.keyboard("{Escape}");
  expect(screen.getByRole("region", { name: "Find a time" })).toBeInTheDocument();
  expect(guests).not.toHaveFocus();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("region", { name: "Find a time" })).toBeNull();
});

it("one Escape closes the New meeting form the by-hand key opened", async () => {
  const { user, find } = await openFindATime();
  await user.click(find.getByRole("button", { name: "Set the time by hand" }));
  await screen.findByRole("form", { name: "New meeting" });
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("form", { name: "New meeting" })).toBeNull();
  expect(screen.getByRole("button", { name: "New meeting" })).toHaveFocus();
});

it("Close and Cancel still close them, with focus back on the key that opened them", async () => {
  const { user, find } = await openFindATime();
  await user.click(find.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("region", { name: "Find a time" })).toBeNull();
  expect(screen.getByRole("button", { name: "New meeting" })).toHaveFocus();

  await user.click(screen.getByRole("button", { name: "New meeting" }));
  const again = within(await screen.findByRole("region", { name: "Find a time" }));
  await user.click(again.getByRole("button", { name: "Set the time by hand" }));
  const form = within(await screen.findByRole("form", { name: "New meeting" }));
  await user.click(form.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("form", { name: "New meeting" })).toBeNull();
  expect(screen.getByRole("button", { name: "New meeting" })).toHaveFocus();
});
