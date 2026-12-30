// Rule C: where focus goes after open, close and a page change. A page arrives with focus on main
// (C.1); a chat in its composer (C.3); Settings' arrows move the pane and ArrowRight enters it
// (C.4); coming back up a crumb finds the row left (C.6); What Atlas knows with nothing in it takes
// ArrowDown on its field (C.2); ArrowUp from Home's first row reaches the ask box (C.8).
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo, settingsTo } from "./open-main-window";
import { sessionLog } from "./open-session";

const rest = () => act(() => (document.activeElement as HTMLElement | null)?.blur());

it("C.1: a page reached from the rail arrives with focus on main, so Tab enters the page", async () => {
  const { user } = await openMainWindow();
  await railTo(user, "Routines");
  await waitFor(() => expect(document.activeElement?.tagName).toBe("MAIN"));
});

it("C.1: the page already open, picked again in the rail, takes focus as an arrival does", async () => {
  const { user } = await openMainWindow();
  await railTo(user, "Routines");
  await waitFor(() => expect(document.activeElement?.tagName).toBe("MAIN"));
  await railTo(user, "Routines");
  await waitFor(() => expect(document.activeElement?.tagName).toBe("MAIN"));
});

it("C.3: a chat arrives with focus in its composer, and a typed letter lands there", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
  const { user } = await openMainWindow({ engine });
  await user.click(await screen.findByRole("button", { name: "Acme" }));
  const box = await screen.findByRole("textbox", { name: "Message Atlas" });
  await waitFor(() => expect(box).toHaveFocus());
  await user.keyboard("x");
  expect(box).toHaveValue("x");
});

it("C.3: the chat already open, picked again in the rail, puts focus back in its composer", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
  const { user } = await openMainWindow({ engine });
  const entry = await screen.findByRole("button", { name: "Acme" });
  await user.click(entry);
  const box = await screen.findByRole("textbox", { name: "Message Atlas" });
  await waitFor(() => expect(box).toHaveFocus());
  await user.click(entry);
  await waitFor(() => expect(box).toHaveFocus());
});

it("C.3: a click in a chat's messages gives the keyboard what scrolls them, not a Tab stop", async () => {
  const engine = new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme moved its renewal to April."],
    ],
    "Acme",
  );
  const { user } = await openMainWindow({ engine });
  await user.click(await screen.findByRole("button", { name: "Acme" }));
  const box = await screen.findByRole("textbox", { name: "Message Atlas" });
  await waitFor(() => expect(box).toHaveFocus());
  await user.click(await within(sessionLog()).findByText("Acme moved its renewal to April."));
  // Home, End and the Page keys scroll what holds focus. Main doesn't scroll a chat: its log does.
  expect(sessionLog()).toHaveFocus();
  expect(sessionLog().tabIndex).toBe(-1);
});

it("C.4: Settings' arrows move the pane with them; ArrowRight goes into the pane", async () => {
  const { user } = await openMainWindow();
  await railTo(user, "Settings");
  await screen.findByRole("region", { name: "Account" });
  rest();
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toHaveAccessibleName(/^You/);
  await user.keyboard("{ArrowDown}");
  const second = document.activeElement;
  const name = second?.textContent?.trim() ?? "";
  const pane = () => screen.getByRole("heading", { level: 2, name }).parentElement;
  await waitFor(() => expect(pane()).toBeInTheDocument());
  expect(document.activeElement).toBe(second);
  await user.keyboard("{ArrowRight}");
  await waitFor(() => expect(pane()?.contains(document.activeElement)).toBe(true));
});

it("C.4: Escape up Settings' crumb puts the keyboard on the section that shows", async () => {
  const { user } = await openMainWindow();
  await railTo(user, "Settings");
  await screen.findByRole("region", { name: "Account" });
  rest();
  await user.keyboard("{ArrowDown}{ArrowDown}");
  const second = document.activeElement;
  const name = second?.textContent?.trim() ?? "";
  await screen.findByRole("heading", { level: 2, name });
  await user.keyboard("{Escape}");
  await screen.findByRole("region", { name: "Account" });
  await waitFor(() => expect(document.activeElement).toHaveAccessibleName(/^You/));
});

it("C.6: back up the crumb from a person, focus is on the row that was left", async () => {
  const engine = new FakeEngine();
  for (const [path, name] of [
    ["people/ana-lima.md", "Ana Lima"],
    ["people/ben-cole.md", "Ben Cole"],
    ["people/cleo-diaz.md", "Cleo Diaz"],
  ] as const)
    engine.rolodexPages.add(
      pageOf(entryOf({ path, name, tab: "clients", relationship: "client" })),
    );
  const { user } = await openMainWindow({ engine });
  await railTo(user, "People");
  const third = await screen.findByRole("button", { name: /Cleo Diaz/ });
  act(() => third.focus());
  await user.keyboard("{Enter}");
  await screen.findByRole("heading", { level: 1, name: "Cleo Diaz" });
  rest();
  await user.keyboard("{Escape}");
  await screen.findByRole("heading", { level: 1, name: "People" });
  await waitFor(() => expect(document.activeElement).toHaveAccessibleName(/Cleo Diaz/));
});

it("C.2: What Atlas knows with nothing in it takes ArrowDown on its field", async () => {
  const { user } = await openMainWindow();
  await settingsTo(user, "Privacy");
  const door = await waitFor(() => {
    const found = document.querySelector<HTMLElement>('[data-ui-anchor="what-atlas-knows"] button');
    if (!found) throw new Error("no door");
    return found;
  });
  await user.click(door);
  await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
  await waitFor(() => expect(screen.getByRole("main")).toHaveFocus());
  rest();
  await user.keyboard("{ArrowDown}");
  expect(screen.getByRole("textbox", { name: "Tell Atlas something to remember" })).toHaveFocus();
});
