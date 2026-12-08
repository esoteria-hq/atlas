// Make's gallery: every file Atlas published as a 4:3 tile, newest first.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { makeBox, makeTask, openMake, publish, tiles } from "./make-world";
import { railTo } from "./open-main-window";
import { atMidday } from "./midday";

atMidday();

afterEach(() => vi.useRealTimers());

const reads = (engine: FakeEngine) =>
  engine.calls.filter((method) => method === "artifact.list").length;

it("shows each published file once, newest first, with nothing under a tile at rest", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png", created_at: Date.now() / 1000 - 60 });
  publish(engine, {
    name: "Acme renewal.pptx",
    kind: "office",
    created_at: Date.now() / 1000 - 30,
  });
  publish(engine, { name: "notes.md", kind: "markdown" });
  await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  expect(tiles().map((tile) => tile.getAttribute("aria-label")?.split(",")[0])).toEqual([
    "Acme renewal.pptx",
    "Harbour.png",
  ]);
  expect(screen.getByRole("heading", { name: "Today" })).toBeVisible();
  for (const caption of document.querySelectorAll("[data-tile-caption]"))
    expect(caption.textContent).toBe("");
  const cover = tiles()[0];
  expect(cover).toHaveTextContent("Acme renewal");
  expect(cover?.textContent).not.toMatch(/Deck/);
});

it("raises a focused tile and names it under, leaving every other caption empty", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Dunes.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  makeBox().focus();
  await user.keyboard("{ArrowDown}");
  const first = tiles()[0];
  expect(document.activeElement).toBe(first);
  expect(first?.querySelector("[data-tile-cell]")).toHaveClass("raise");
  const captions = [...document.querySelectorAll("[data-tile-caption]")];
  expect(captions[0]?.textContent).toMatch(/^Harbour/);
  expect(captions[1]?.textContent).toBe("");
});

it("offers the kinds that have pieces, and filters by them", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Pitch.pptx", kind: "office" });
  const { user } = await openMake(engine);
  const control = await screen.findByRole("tablist", { name: "Which pieces to show" });
  expect(
    within(control)
      .getAllByRole("tab")
      .map((tab) => tab.textContent),
  ).toEqual(["All", "Pictures", "Decks"]);
  await user.click(within(control).getByRole("tab", { name: "Decks" }));
  expect(tiles().map((tile) => tile.getAttribute("aria-label")?.split(",")[0])).toEqual([
    "Pitch.pptx",
  ]);
});

it("folds the kinds past the third into Atlas's own More menu, which never lists More", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Pitch.pptx", kind: "office" });
  publish(engine, { name: "Plan.docx", kind: "office" });
  publish(engine, { name: "Pipeline.xlsx", kind: "office" });
  const { user } = await openMake(engine);
  await screen.findByRole("tablist", { name: "Which pieces to show" });
  expect(screen.queryByRole("combobox", { name: /More kinds/ })).toBeNull();

  await user.click(screen.getByRole("button", { name: "More kinds" }));
  const menu = await screen.findByRole("menu");
  expect(
    within(menu)
      .getAllByRole("menuitemradio")
      .map((item) => [item.textContent, item.getAttribute("aria-checked")]),
  ).toEqual([
    ["Documents", "false"],
    ["Sheets", "false"],
  ]);

  await user.click(within(menu).getByRole("menuitemradio", { name: "Sheets" }));
  expect(tiles().map((tile) => tile.getAttribute("aria-label")?.split(",")[0])).toEqual([
    "Pipeline.xlsx",
  ]);
  const key = screen.getByRole("button", { name: "More kinds: Sheets" });
  expect(key).toHaveTextContent("Sheets");
  await user.click(key);
  expect(
    within(await screen.findByRole("menu")).getByRole("menuitemradio", { name: "Sheets" }),
  ).toHaveAttribute("aria-checked", "true");
});

it("says what appears here when nothing was made", async () => {
  await openMake();
  expect(await screen.findByText("Say what to make and it appears here.")).toBeVisible();
});

it("says what was not read when the files can't be", async () => {
  const engine = new FakeEngine();
  engine.handlers["artifact.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "broken" });
  await openMake(engine);
  expect(
    await screen.findByText("Atlas couldn't read what it made. Nothing was changed."),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
});

it("leads the grid with the make, lit, reads every 3 s, and becomes the piece", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a summary of Acme{Enter}");
  const run = await engine.nextRun();
  const making = await screen.findByText("Atlas is making something.");
  expect(making).toBeVisible();
  const tile = document.querySelector("[data-making]");
  expect(tile).not.toBeNull();
  expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
  expect(within(tile as HTMLElement).getByRole("status")).toBeInTheDocument();
  const before = reads(engine);
  await act(() => vi.advanceTimersByTimeAsync(6_100));
  expect(reads(engine) - before).toBeGreaterThanOrEqual(2);
  publish(engine, { name: "Acme summary.pdf", kind: "pdf", session_id: run.sessionId });
  await act(() => vi.advanceTimersByTimeAsync(3_100));
  await waitFor(() => expect(document.querySelector("[data-making]")).toBeNull());
  expect(tiles()[0]?.getAttribute("aria-label")).toMatch(/^Acme summary\.pdf/);
  expect(tiles()[0]?.closest("li")).toHaveClass("animate-open");
  expect(screen.queryByText("Atlas is making something.")).toBeNull();
  const after = reads(engine);
  await act(() => vi.advanceTimersByTimeAsync(9_000));
  expect(reads(engine)).toBe(after);
});

it("turns a make that ended with nothing into Atlas's own words, and Try again refills the box", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.click(screen.getByRole("button", { name: /^What to make: / }));
  await user.click(await screen.findByRole("menuitemradio", { name: "Deck" }));
  await user.type(makeBox(), "the Acme renewal{Enter}");
  const run = await engine.nextRun();
  makeTask(engine, run.sessionId, "running");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  run.complete(
    "I can't make a deck here because no deck tool is connected to this profile right now, so I wrote the outline instead. Here it is.",
  );
  makeTask(engine, run.sessionId, "completed");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  const ended = await screen.findByText(
    "I can't make a deck here because no deck tool is connected to this profile right now, so…",
  );
  expect(ended.closest("[role=alert]")).toBeNull();
  expect(screen.getByRole("button", { name: "Open the chat" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(makeBox()).toHaveValue("the Acme renewal");
  expect(screen.getByRole("button", { name: "What to make: Deck" })).toBeVisible();
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(1);
});

it("keeps an unfinished make and Try again after leaving Make", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a deck for the Acme renewal{Enter}");
  const run = await engine.nextRun();
  makeTask(engine, run.sessionId, "running");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  run.complete("I wrote the outline.");
  makeTask(engine, run.sessionId, "completed");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(await screen.findByText("I wrote the outline.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();

  await railTo(user, "Home");
  await railTo(user, "Make");

  expect(await screen.findByText("I wrote the outline.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
});

it("keeps the original tile on a refused retry and replaces it only when Atlas accepts a retry", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a deck for the Acme renewal{Enter}");
  const original = await engine.nextRun();
  original.complete("I wrote the outline.");
  makeTask(engine, original.sessionId, "completed");
  await act(() => vi.advanceTimersByTimeAsync(1_100));

  const submit = engine.handlers["prompt.submit"];
  engine.handlers["prompt.submit"] = (_params, exchange) =>
    exchange.refuse({ code: -32602, message: "This retry was refused." });
  await user.click(await screen.findByRole("button", { name: "Try again" }));
  expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(1);
  await user.type(makeBox(), "{Enter}");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(2);
  expect(screen.getByText("I wrote the outline.")).toBeVisible();
  expect(screen.getAllByRole("button", { name: "Try again" })).toHaveLength(1);

  engine.handlers["prompt.submit"] = submit;
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await user.type(makeBox(), " with next steps{Enter}");
  const retry = await engine.nextRun();
  retry.complete("I wrote the revised outline.");
  makeTask(engine, retry.sessionId, "completed");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(await screen.findByText("I wrote the revised outline.")).toBeVisible();
  expect(screen.queryByText("I wrote the outline.")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByText("I wrote the revised outline.")).toBeNull();
});

it("says Atlas has a question while the make's chat waits on the answer, offers the chat alone, and keeps it after the user leaves", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a 4 slide deck for my northwind renewal call{Enter}");
  const run = await engine.nextRun();
  makeTask(engine, run.sessionId, "running");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  run.complete("Here's the plan for the four slides. Does this outline work?");
  makeTask(engine, run.sessionId, "waiting", "answer");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(await screen.findByText("Atlas has a question")).toBeVisible();
  expect(screen.getByRole("button", { name: "Open the chat" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  expect(screen.queryByText("Atlas is making something.")).toBeNull();
  const listed = () => engine.calls.filter((method) => method === "task.list").length;
  const quiet = listed();
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(listed() - quiet).toBeLessThanOrEqual(1);
  await railTo(user, "Home");
  await railTo(user, "Make");
  await screen.findByRole("heading", { level: 1, name: "Make" });
  expect(await screen.findByText("Atlas has a question")).toBeVisible();
  expect(screen.getByRole("button", { name: "Open the chat" })).toBeVisible();
  await waitFor(() => expect(screen.queryByText("Atlas is making something.")).toBeNull());
});

it("says a make stuck at its step limit waits on the user, with the chat alone", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "a deck for the Acme renewal{Enter}");
  const run = await engine.nextRun();
  run.complete("I've built two of the four slides.");
  makeTask(engine, run.sessionId, "waiting", "iterations");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(await screen.findByText("Atlas reached its step limit")).toBeVisible();
  expect(screen.getByRole("button", { name: "Open the chat" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
});

it("says Atlas's words in a make that ended as plain text, never cut at a list's number", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user } = await openMake(engine);
  await user.type(makeBox(), "3 slides for my fabrikam kickoff{Enter}");
  const run = await engine.nextRun();
  makeTask(engine, run.sessionId, "running");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  run.complete("Here's the shape:\n\n**1. Why we're here.** The goal.\n2. The plan");
  makeTask(engine, run.sessionId, "completed");
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(await screen.findByText("Here's the shape: Why we're here.")).toBeVisible();
});

it("says the file space is nearly full, and Manage sorts by size", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Small.png", size: 10 });
  publish(engine, { name: "Large.png", size: 9_000_000 });
  const list = engine.handlers["artifact.list"];
  engine.handlers["artifact.list"] = (params, exchange) =>
    list(params, {
      ...exchange,
      answer: (result) => exchange.answer({ ...result, warning: true }),
    });
  const { user } = await openMake(engine);
  expect(await screen.findByText("Atlas's file space is nearly full.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Manage" }));
  expect(tiles().map((tile) => tile.getAttribute("aria-label")?.split(",")[0])).toEqual([
    "Large.png",
    "Small.png",
  ]);
});
