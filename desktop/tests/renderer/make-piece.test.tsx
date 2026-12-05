// An opened piece on Make.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MAKING_EVERY_MS } from "../../src/renderer/app/make/MakePage";
import { FakeEngine } from "./fake-engine";
import { makeBox, openMake, publish, sentIn, tiles } from "./make-world";

afterEach(() => vi.useRealTimers());

const opened = () => document.querySelector<HTMLElement>("[data-piece-open]");

async function makeTwoVersions(engine: FakeEngine) {
  const window = await openMake(engine);
  await window.user.click(screen.getByRole("button", { name: /^What to make: / }));
  await window.user.click(await screen.findByRole("menuitemradio", { name: "Deck" }));
  await window.user.type(makeBox(), "the Acme renewal{Enter}");
  const run = await engine.nextRun();
  run.complete("Here is the deck.");
  const now = Date.now() / 1000;
  publish(engine, {
    name: "Acme v1.pptx",
    kind: "office",
    session_id: run.sessionId,
    created_at: now - 20,
  });
  publish(engine, {
    name: "Acme v2.pptx",
    kind: "office",
    session_id: run.sessionId,
    created_at: now - 10,
  });
  // Driven by the clock: on the wall clock the window's 3 s read raced waitFor's own 3 s and
  // failed.
  await act(() => vi.advanceTimersByTimeAsync(MAKING_EVERY_MS + 100));
  return { ...window, run };
}

it("opens a tile in place and Escape brings focus back to that tile", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Dunes.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  const second = tiles()[1];
  second?.focus();
  await user.keyboard("{Enter}");
  expect(opened()).not.toBeNull();
  expect(tiles()).toHaveLength(0);
  expect(makeBox).toThrow();
  expect(screen.getByRole("textbox", { name: "Say what to change" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "Versions" })).toBeNull();
  expect(document.querySelectorAll(".dotlight")).toHaveLength(1);
  expect(document.querySelectorAll("[data-card-say]")).toHaveLength(1);
  expect(
    screen.getByLabelText("Say what to change", { selector: "[data-card-say]" }),
  ).toHaveTextContent(/and say it$/);
  const keys = within(opened() as HTMLElement)
    .getAllByRole("button")
    .filter((key) => key.closest(".flex.flex-none"));
  expect(keys.length).toBeLessThanOrEqual(3);
  expect(document.querySelectorAll("[data-main-key]")).toHaveLength(1);
  expect(document.querySelector("[data-main-key]")).toHaveTextContent("Download");
  (document.querySelector("[data-piece-frame]") as HTMLElement).focus();
  await user.keyboard("{Escape}");
  await waitFor(() => expect(opened()).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(tiles()[1]));
});

it("shows the top bar's Back on an open piece, and Back stays on Make, back on the tile that opened it", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Dunes.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  const bar = screen.getByRole("navigation", { name: "Breadcrumb" });
  expect(within(bar).queryByRole("button", { name: "Back" })).toBeNull();
  const dunes = () => screen.getByRole("button", { name: /^Dunes\.png,/ });
  await user.click(dunes());
  expect(opened()).not.toBeNull();
  await waitFor(() => expect(document.title).toBe("Dunes.png · Make · Atlas"));
  await user.click(within(bar).getByRole("button", { name: "Back" }));
  await waitFor(() => expect(opened()).toBeNull());
  expect(screen.getByRole("heading", { level: 1, name: "Make" })).toBeVisible();
  await waitFor(() => expect(document.activeElement).toBe(dunes()));
  expect(within(bar).queryByRole("button", { name: "Back" })).toBeNull();
});

it("numbers a made piece's versions, shows the newest, and names an older one in the words sent", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  const { user, run } = await makeTwoVersions(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  const versions = await screen.findByRole("region", { name: "Versions" });
  const keys = within(versions).getAllByRole("button");
  expect(keys.map((key) => key.getAttribute("aria-label"))).toEqual([
    "Version 2, Acme v2.pptx",
    "Version 1, Acme v1.pptx",
  ]);
  expect(keys[0]).toHaveAttribute("aria-pressed", "true");
  await user.click(keys[1] as HTMLElement);
  expect(keys[1]).toHaveAttribute("aria-pressed", "true");
  await user.type(
    screen.getByRole("textbox", { name: "Say what to change" }),
    "make it warmer{Enter}",
  );
  await waitFor(() =>
    expect(sentIn(engine, run.sessionId).at(-1)).toBe("About Acme v1.pptx: make it warmer"),
  );
  await user.click(within(opened() as HTMLElement).getByRole("button", { name: "Details" }));
  expect(within(opened() as HTMLElement).getByText("the Acme renewal")).toBeVisible();
});

it("a change to a piece made in an earlier window reaches its chat, which this window never opened", async () => {
  const engine = new FakeEngine();
  engine.seed("chat-earlier", [
    ["rep", "Make a deck: the Acme renewal"],
    ["atlas", "Here is the deck."],
  ]);
  publish(engine, { name: "Acme.pptx", kind: "office", session_id: "chat-earlier" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  await user.type(
    await screen.findByRole("textbox", { name: "Say what to change" }),
    "make it warmer{Enter}",
  );
  await waitFor(() => expect(sentIn(engine, "chat-earlier").at(-1)).toBe("make it warmer"));
});

it("deletes only on a second press within 4 s, and the key's words come back after", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  publish(engine, { name: "Dunes.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  await user.click(tiles()[0] as HTMLElement);
  await user.click(screen.getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name: "Delete" }));
  const key = await screen.findByRole("button", { name: "Delete for good" });
  expect(engine.calls).not.toContain("artifact.delete");
  await act(() => vi.advanceTimersByTimeAsync(4_100));
  expect(screen.queryByRole("button", { name: "Delete for good" })).toBeNull();
  expect(key).toHaveAccessibleName("More");
  await user.click(screen.getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name: "Delete" }));
  await user.click(await screen.findByRole("button", { name: "Delete for good" }));
  await waitFor(() => expect(engine.calls).toContain("artifact.delete"));
  await waitFor(() => expect(opened()).toBeNull());
  await waitFor(() => expect(document.activeElement?.getAttribute("aria-label")).toMatch(/^Dunes/));
});
