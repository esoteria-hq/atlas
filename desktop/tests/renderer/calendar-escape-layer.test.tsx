// Find a time and the New meeting form close on one Escape wherever focus is, as a card or sheet
// does.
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
  const find = within(await screen.findByRole("dialog", { name: "Find a time" }));
  return { user, find };
}

it("one Escape closes Find a time, and focus goes back to the key that opened it", async () => {
  const { user } = await openFindATime();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog", { name: "Find a time" })).toBeNull();
  expect(screen.getByRole("button", { name: "New meeting" })).toHaveFocus();
});

it("one Escape closes it with a free block pressed, focus off the guests field", async () => {
  const { user, find } = await openFindATime();
  const blocks = within(find.getByRole("group", { name: "Free times" })).getAllByRole("button");
  await user.click(blocks[0] as HTMLElement);
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog", { name: "Find a time" })).toBeNull();
});

it("Escape in a field with words typed leaves the field first, and the next press closes the window", async () => {
  const { user, find } = await openFindATime();
  const guests = find.getByRole("textbox", { name: "Guests" });
  await user.type(guests, "Pri");
  await user.keyboard("{Escape}");
  expect(screen.getByRole("dialog", { name: "Find a time" })).toBeInTheDocument();
  expect(guests).not.toHaveFocus();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog", { name: "Find a time" })).toBeNull();
});

it("one Escape closes the New meeting form the by-hand key opened", async () => {
  const { user, find } = await openFindATime();
  await user.click(find.getByRole("button", { name: "Set the time by hand" }));
  await screen.findByRole("form", { name: "New meeting" });
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("form", { name: "New meeting" })).toBeNull();
  expect(screen.getByRole("button", { name: "New meeting" })).toHaveFocus();
});

it("a press outside closes an untouched window, and never one with words typed in it", async () => {
  const { user, find } = await openFindATime();
  await user.type(find.getByRole("textbox", { name: "Guests" }), "Pri");
  const outside = async () => {
    const scrim = screen.getByRole("dialog").previousElementSibling;
    if (scrim) await user.click(scrim);
  };
  await outside();
  expect(screen.getByRole("dialog", { name: "Find a time" })).toBeInTheDocument();
  await user.click(find.getByRole("button", { name: "Close" }));

  await user.click(screen.getByRole("button", { name: "New meeting" }));
  await screen.findByRole("dialog", { name: "Find a time" });
  await outside();
  expect(screen.queryByRole("dialog", { name: "Find a time" })).toBeNull();
});

it("a press outside keeps guests picked by their chips, though nothing was typed", async () => {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "user", address: "user@example.com", provider: "google" }];
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: "New meeting" }));
  const find = within(await screen.findByRole("dialog", { name: "Find a time" }));
  const blocks = within(find.getByRole("group", { name: "Free times" })).getAllByRole("button");
  await user.click(blocks[0] as HTMLElement);
  const scrim = screen.getByRole("dialog").previousElementSibling;
  if (scrim) await user.click(scrim);
  expect(screen.getByRole("dialog", { name: "Find a time" })).toBeInTheDocument();
});

it("Escape from a time leaves a form with words in it open", async () => {
  const { user, find } = await openFindATime();
  await user.click(find.getByRole("button", { name: "Set the time by hand" }));
  const form = within(await screen.findByRole("dialog", { name: "New meeting" }));
  await user.type(form.getByLabelText("Title"), "Kickoff");
  await user.click(form.getByRole("combobox", { name: "Starts" }));
  await user.keyboard("{Escape}{Escape}");
  expect(form.getByLabelText("Title")).toHaveValue("Kickoff");
});

it("what the user is asking on the Calendar outlives a form they open and leave", async () => {
  const { user, find } = await openFindATime();
  await user.click(find.getByRole("button", { name: "Close" }));
  const ask = screen.getByRole("textbox", { name: /Ask about your calendar/ });
  await user.type(ask, "When is Priya free");
  await user.click(screen.getByRole("button", { name: "New meeting" }));
  await user.click(await screen.findByRole("button", { name: "Set the time by hand" }));
  await user.click(await screen.findByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("textbox", { name: /Ask about your calendar/ })).toHaveTextContent(
    "When is Priya free",
  );
});

it("Close and Cancel still close them, with focus back on the key that opened them", async () => {
  const { user, find } = await openFindATime();
  await user.click(find.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog", { name: "Find a time" })).toBeNull();
  expect(screen.getByRole("button", { name: "New meeting" })).toHaveFocus();

  await user.click(screen.getByRole("button", { name: "New meeting" }));
  const again = within(await screen.findByRole("dialog", { name: "Find a time" }));
  await user.click(again.getByRole("button", { name: "Set the time by hand" }));
  const form = within(await screen.findByRole("dialog", { name: "New meeting" }));
  await user.click(form.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("form", { name: "New meeting" })).toBeNull();
  expect(screen.getByRole("button", { name: "New meeting" })).toHaveFocus();
});
