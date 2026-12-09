// A held Return on a start key.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { connectionView } from "./fake-connections";
import type { FakeEngine } from "./fake-engine";
import { engineWith, open } from "./work-fixtures";

const REPEATS = 20;

const main = () => screen.getByRole("main");
const box = () => main().querySelector<HTMLTextAreaElement>("[data-area-box]");
const said = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "prompt.submit" ? [(request.params as { text: string }).text] : [],
  );

const REPEAT_MS = 35;

/**
 * As the browser does: the first keydown presses a focused button; each repeat goes to whatever
 * holds focus then.
 */
async function holdReturn(key: HTMLElement) {
  await act(async () => {
    fireEvent.keyDown(document.body, { key: "Tab", code: "Tab" });
    key.focus();
  });
  if (fireEvent.keyDown(key, { key: "Enter", code: "Enter" })) key.click();
  for (let i = 0; i < REPEATS; i += 1) {
    await act(() => new Promise((done) => setTimeout(done, REPEAT_MS)));
    const at = document.activeElement ?? document.body;
    const pressed = fireEvent.keyDown(at, { key: "Enter", code: "Enter", repeat: true });
    if (pressed && at instanceof HTMLButtonElement) at.click();
  }
  fireEvent.keyUp(document.activeElement ?? document.body, { key: "Enter", code: "Enter" });
}

afterEach(() => {
  document.documentElement.removeAttribute("data-keyboard");
});

it("sends nothing when Return is held on a start that fills the box", async () => {
  const engine = engineWith();
  engine.providers = [...engine.providers, "hubspot" as never];
  engine.connections.push(connectionView("hubspot-1", { provider: "hubspot", address: "acme" }));
  const { user } = await open(engine, "Sales");
  await user.click(await within(main()).findByRole("button", { name: /^All \d+$/ }));
  const key = await within(main()).findByRole("button", { name: "Quiet big deals chased" });
  await holdReturn(key);
  await waitFor(() => expect(box()?.value).toMatch(/^In HubSpot, find every deal/));
  await new Promise((done) => setTimeout(done, 100));
  expect(said(engine)).toEqual([]);
  expect(engine.calls).not.toContain("session.create");
});

it("sends nothing when Return is held on an unfinished start", async () => {
  const engine = engineWith();
  await open(engine, "Sales");
  const key = await within(main()).findByRole("button", { name: "People to sell to" });
  await holdReturn(key);
  await waitFor(() => expect(document.activeElement).toBe(box()));
  await new Promise((done) => setTimeout(done, 100));
  expect(said(engine)).toEqual([]);
  expect(engine.calls).not.toContain("session.create");
  expect(box()?.value).toBe("");
});

it("begins exactly one run when Return is held on a whole start that reads", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Sales");
  await user.click(await within(main()).findByRole("button", { name: /^All \d+$/ }));
  const key = await within(main()).findByRole("button", { name: "Will you hit the quarter" });
  await holdReturn(key);
  await waitFor(() => expect(said(engine)).toHaveLength(1));
  await new Promise((done) => setTimeout(done, 200));
  expect(said(engine)).toEqual([
    "Are we going to hit the quarter? Look at my pipeline and tell me how much is at risk of slipping.",
  ]);
  expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue("");
});

it("sends nothing and does not open the menu again when Return is held on a pick from the box's own menu, with words typed", async () => {
  const engine = engineWith();
  const { user } = await open(engine, "Sales");
  await waitFor(() => expect(box()).not.toBeNull());
  await user.click(box() as HTMLElement);
  await user.keyboard("acme corp");
  const startKey = within(main()).getByRole("button", { name: /^What to start: / });
  await user.click(startKey);
  const pick = within(await screen.findByRole("menu")).getByRole("menuitemradio", {
    name: "People to sell to",
  });
  let shown = true;
  let reopened = 0;
  const watch = new MutationObserver(() => {
    const now = document.querySelector('[role="menu"]') !== null;
    if (now && !shown) reopened += 1;
    shown = now;
  });
  watch.observe(document.body, { childList: true, subtree: true });
  await holdReturn(pick);
  await new Promise((done) => setTimeout(done, 150));
  watch.disconnect();
  expect(reopened).toBe(0);
  expect(document.activeElement).toBe(startKey);
  expect(screen.queryByRole("menu")).toBeNull();
  expect(said(engine)).toEqual([]);
  expect(engine.calls).not.toContain("session.create");
  expect(box()?.value).toBe("acme corp");
  expect(startKey).toHaveAccessibleName("What to start: People to sell to");
});
