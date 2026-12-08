import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

const PATH = "people/indigo-example.md";
const STALE = "A later change touched the same page; undo that one first.";

afterEach(() => vi.restoreAllMocks());

async function openHistory() {
  const engine = new FakeEngine();
  engine.rolodexPages.add(pageOf(entryOf({ path: PATH, name: "Indigo Example" })));
  engine.rolodexPages.changes = [
    { id: "note-one", why: "note: Fixture note one" },
    { id: "note-two", why: "note: Fixture note two" },
    { id: "older", why: "note: Older fixture note" },
  ].map((change) => ({
    ...change,
    at: "2026-10-09T08:00:00+00:00",
    by: "user",
    paths: [PATH],
  }));
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Rolodex");
  await user.click(await screen.findByRole("button", { name: "Indigo Example" }));
  await user.click(await screen.findByRole("button", { name: "History", exact: true }));
  const history = within(await screen.findByRole("dialog", { name: "History" }));
  const first = await history.findByRole("button", { name: "Undo: note: Fixture note one" });
  const sent = () =>
    engine.requests.filter(({ method }) => method === "rolodex.undo").map(({ params }) => params);
  return { user, engine, history, first, sent };
}

it("does not send a second Undo for the same note just after it succeeded", async () => {
  const clock = vi.spyOn(performance, "now").mockReturnValue(1000);
  const { user, engine, history, first, sent } = await openHistory();
  await user.click(first);
  await history.findByRole("button", { name: "Undo: Undo, from History" });
  await waitFor(() => expect(first).toBeEnabled());

  engine.rolodexPages.touchedSince.add("note-one");
  await user.click(first);
  expect(sent()).toEqual([expect.objectContaining({ change: "note-one" })]);
  expect(history.queryByRole("alert")).not.toBeInTheDocument();
  expect(history.getAllByRole("button", { name: "Undo: Undo, from History" })).toHaveLength(1);

  clock.mockReturnValue(2000);
  await user.click(first);
  expect(await history.findByRole("alert")).toHaveTextContent(STALE);
  expect(engine.rolodexPages.undone).toEqual(["note-one"]);
  expect(sent()).toHaveLength(2);
});

it("lets another note through immediately and leaves a refused note retryable", async () => {
  vi.spyOn(performance, "now").mockReturnValue(1000);
  const { user, engine, history, first, sent } = await openHistory();
  await user.click(first);
  await history.findByRole("button", { name: "Undo: Undo, from History" });
  const second = history.getByRole("button", { name: "Undo: note: Fixture note two" });
  await waitFor(() => expect(second).toBeEnabled());
  await user.click(second);
  await waitFor(() => expect(engine.rolodexPages.undone).toEqual(["note-one", "note-two"]));

  const older = history.getByRole("button", { name: "Undo: note: Older fixture note" });
  await waitFor(() => expect(older).toBeEnabled());
  engine.rolodexPages.touchedSince.add("older");
  await user.click(older);
  expect(await history.findByRole("alert")).toHaveTextContent(STALE);
  await waitFor(() => expect(older).toBeEnabled());

  engine.rolodexPages.touchedSince.delete("older");
  await user.click(older);
  await waitFor(() =>
    expect(engine.rolodexPages.undone).toEqual(["note-one", "note-two", "older"]),
  );
  expect(sent()).toHaveLength(4);
  expect(history.queryByRole("alert")).not.toBeInTheDocument();
});
