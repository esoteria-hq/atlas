// The hand on the Library's shelf: moving across a piece leafs through it, and Space lifts it off
// into a quick look that goes on from piece to piece and sets it back where it stood.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { resetSyncState } from "../../src/renderer/store/sync-state";
import { FakeEngine } from "./fake-engine";
import { acrossChats } from "./make-sites-fixtures";
import { publish } from "./make-world";
import { openMainWindow, railTo } from "./open-main-window";

afterEach(() => {
  resetSyncState();
  acrossChats(null);
});

const DECK =
  "<!-- Slide number: 1 -->\n# Ship it in March\n<!-- Slide number: 2 -->\n# Who owns what\n<!-- Slide number: 3 -->\n# Next steps";

async function openShelf(more: readonly string[] = []) {
  const engine = new FakeEngine();
  const words = (name: string, text: string, ago: number) => {
    const file = publish(engine, {
      name,
      kind: "office",
      created_at: Math.floor(Date.now() / 1000) - ago,
    });
    engine.publishedBytes.set(file.id, new TextEncoder().encode(text));
  };
  words("Launch plan.pptx", DECK, 30);
  words("Terms.docx", "# Renewal terms\n\n120 seats a year.", 60);
  more.forEach((name, i) => words(name, "# More", 90 + i * 30));
  const opened = await openMainWindow({ engine });
  await railTo(opened.user, "Library");
  const piece = (name: RegExp) => screen.getByRole("button", { name });
  await screen.findByText("Ship it in March");
  return { ...opened, deck: piece(/^Launch plan/), piece };
}

const look = () => screen.findByRole("dialog");

/** Space pressed or let go on `on` at a time of its own, so a slow machine's tap is still a tap. */
function space(on: HTMLElement, type: "keydown" | "keyup", at: number): void {
  const event = new KeyboardEvent(type, { key: " ", bubbles: true, cancelable: true });
  Object.defineProperty(event, "timeStamp", { value: at });
  fireEvent(on, event);
}

/** Space, tapped where the focus is. */
async function tapSpace(): Promise<void> {
  space(document.activeElement as HTMLElement, "keydown", 1_000);
  await look();
  space(document.activeElement as HTMLElement, "keyup", 1_080);
}

it("leafs through a deck as the hand crosses it, and goes back to its first as it leaves", async () => {
  const { deck } = await openShelf();
  const stand = deck.closest("li");
  const art = deck.querySelector("[data-tile-cell]");
  if (!stand || !art) throw new Error("no piece");
  art.getBoundingClientRect = () => new DOMRect(0, 0, 300, 200);
  const move = (clientX: number, movementX: number) => {
    const event = new MouseEvent("pointermove", { bubbles: true, clientX });
    Object.defineProperties(event, { movementX: { value: movementX }, movementY: { value: 0 } });
    fireEvent(stand, event);
  };
  // The shelf going by under a still pointer turns nothing.
  move(150, 0);
  expect(deck).toHaveTextContent("Ship it in March");
  move(150, 5);
  expect(deck).toHaveTextContent("Who owns what");
  expect(deck.querySelectorAll("[data-leaf-marks] > *")).toHaveLength(3);
  move(299, 5);
  expect(deck).toHaveTextContent("Next steps");
  fireEvent.pointerLeave(stand);
  expect(deck).toHaveTextContent("Ship it in March");
});

/** jsdom lays nothing out: each piece where `at` puts it, by its name. */
function standAt(at: Readonly<Record<string, readonly [x: number, y: number]>>): void {
  for (const piece of document.querySelectorAll<HTMLElement>("[data-look]")) {
    const [x, y] = at[piece.querySelector("[data-piece-name]")?.textContent ?? ""] ?? [0, 0];
    piece.getBoundingClientRect = () => new DOMRect(x, y, 100, 100);
  }
}

it("looks with Space, turns with the arrows, and goes on to the piece beside it on screen", async () => {
  const { user, deck, piece } = await openShelf(["Below.docx"]);
  // The one after it in the page stands under it; what is beside it comes later.
  standAt({ "Launch plan": [0, 0], Terms: [0, 200], Below: [200, 0] });
  deck.focus();
  await tapSpace();
  const up = await look();
  expect(up).toHaveAccessibleName("Launch plan");
  expect(within(up).getByRole("status")).toHaveTextContent("1 of 3");
  await user.keyboard("{ArrowRight}{ArrowRight}");
  expect(within(up).getByRole("status")).toHaveTextContent("3 of 3");
  await user.keyboard("{ArrowRight}");
  expect(await look()).toHaveAccessibleName("Below");
  await user.keyboard("{ArrowLeft}");
  expect(await look()).toHaveAccessibleName("Launch plan");
  expect(within(await look()).getByRole("status")).toHaveTextContent("3 of 3");
  await user.keyboard("{ArrowDown}");
  expect(await look()).toHaveAccessibleName("Terms");
  await user.keyboard("{ArrowUp}{ArrowDown}{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await waitFor(() => expect(piece(/^Terms/)).toHaveFocus());
});

it("keeps a piece's own keys out of Tab's way, and gives the keyboard letters for them", async () => {
  const { user, deck } = await openShelf();
  const stand = deck.closest("li") as HTMLElement;
  for (const key of within(stand).getAllByRole("button"))
    if (key !== deck) expect(key).toHaveAttribute("tabindex", "-1");
  expect(deck).toHaveAttribute("aria-keyshortcuts", "Space P X");
  deck.focus();
  await user.keyboard("x");
  expect(screen.getByRole("button", { name: "Download selected · 1" })).toBeVisible();
  await user.keyboard("p");
  const pinned = await screen.findByRole("region", { name: "Pinned" });
  expect(within(pinned).getByRole("button", { name: /^Launch plan/ })).toBeVisible();
});

it("looks at an app with no picture of it as its own name in its window", async () => {
  acrossChats([
    {
      id: "job-1",
      session_id: "chat-app",
      title: "Build a pricing calculator",
      agent: "atlas",
      where: "cloud_computer",
      project: "pricing-calculator",
      state: "failed",
      started_at: Math.floor(Date.now() / 1000) - 9_000,
    },
  ]);
  const { user } = await openShelf();
  await user.click(await screen.findByRole("button", { name: "Look at pricing-calculator" }));
  const up = await look();
  expect(up.querySelector("[data-app-cover]")).toHaveTextContent("pricing-calculator");
});

it("closes with Space, and opens the piece itself with Return", async () => {
  const { user, deck } = await openShelf();
  deck.focus();
  await tapSpace();
  await user.keyboard(" ");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await user.click(screen.getByRole("button", { name: "Look at Launch plan" }));
  await look();
  await user.keyboard("{Enter}");
  expect(await screen.findByRole("heading", { level: 1, name: "Launch plan" })).toBeVisible();
});

it("leaves Space to a field, whose Escape takes its words back", async () => {
  const { user } = await openShelf();
  await user.type(screen.getByRole("textbox", { name: "Find in library" }), "launch plan");
  expect(screen.queryByRole("dialog")).toBeNull();
  const find = screen.getByRole("textbox", { name: "Find in library" });
  expect(find).toHaveValue("launch plan");
  await user.keyboard("{Escape}");
  expect(find).toHaveValue("");
  expect(find).toHaveFocus();
});

it("closes as a held Space is let go, and never for a tap heard late", async () => {
  const { deck } = await openShelf();
  deck.focus();
  space(deck, "keydown", 1_000);
  const up = await look();
  space(up, "keyup", 1_090);
  expect(screen.getByRole("dialog")).toBeVisible();
  space(up, "keyup", 2_000);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});
