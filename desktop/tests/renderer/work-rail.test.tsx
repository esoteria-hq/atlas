// The rail's pages (FIX-SPEC-R6 S3, R156, R208; ESO-415): the day and the records, groups a screen
// reader hears, with the Work row between them and the work areas it shows or hides under it (its
// own tests are rail-menus.test.tsx); the rail's fade, its fold and its pinned head and foot.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SHORT_OPEN_ROWS } from "../../src/renderer/app/shell/Rail";
import { bringClear, FadeScroll } from "../../src/renderer/components/fade-scroll";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });

it("reads the day, the work areas and the records as groups, the Work row before the areas", async () => {
  await openMainWindow({ engine: new FakeEngine() });
  const groups = ["Today", "Work areas", "Records"].map((name) =>
    within(rail()).getByRole("group", { name }).querySelectorAll("button"),
  );
  expect(groups.map((buttons) => [...buttons].map((b) => b.textContent))).toEqual([
    ["Home", "Needs you"],
    ["Sales", "Marketing", "Finance", "Operations", "Make"],
    ["Calendar", "Rolodex", "Routines"],
  ]);
  const work = within(rail()).getByRole("button", { name: "Work" });
  expect(
    work.compareDocumentPosition(within(rail()).getByRole("group", { name: "Work areas" })),
  ).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  const words = rail().textContent ?? "";
  for (const absent of ["Documents", "All chats", "What Atlas did"])
    expect(words).not.toContain(absent);
});

it("folded, under 675 px of window height, steps rows to 28 px, 2 px apart, and group gaps to 6 px (R211, 10.21 G4)", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  // jsdom draws no layout: each row and gap carries the short window's step by its class.
  const rows = within(rail()).getAllByRole("button");
  for (const name of ["Home", "Work", "Routines"]) {
    const row = rows.find((b) => b.getAttribute("aria-label") === name);
    // Important, so it wins over the 760 px rule that also matches a 560 px window.
    expect(row, name).toHaveClass("[@media(max-height:674px)]:h-7!");
  }
  // The open rail's gap-0 under 760 px holds folded too; under the short rows' ceiling the 2 px come
  // back, so a short row keeps its room.
  for (const group of [
    ...within(rail()).getAllByRole("group"),
    rail().querySelector<HTMLElement>("[data-rail-pages]"),
    rail().querySelector<HTMLElement>("[data-rail-foot]"),
  ])
    expect(group).toHaveClass("[@media(max-height:674px)]:gap-0.5!");
});

it("fades the chat list's top edge too once a row is cut or hidden above (R213, 10.21 F2)", async () => {
  const engine = new FakeEngine();
  for (const n of [1, 2, 3, 4, 5, 6])
    engine.seed(`chat-${n}`, [["rep", `Question ${n}`]], `Chat ${n}`);
  await openMainWindow({ engine });
  const list = await waitFor(() => {
    const found = document.querySelector<HTMLElement>("[data-rail-chats]");
    if (!found) throw new Error("no chat list");
    return found;
  });
  let top = 0;
  Object.defineProperty(list, "scrollTop", { get: () => top, configurable: true });
  Object.defineProperty(list, "clientHeight", { get: () => 100, configurable: true });
  Object.defineProperty(list, "scrollHeight", { get: () => 200, configurable: true });
  const rows = [...list.querySelectorAll<HTMLElement>("[data-fade-row]")];
  expect(rows).toHaveLength(6);
  stubBoxes(
    list,
    0,
    100,
    rows.map((row, n) => [row, n * 33, n * 33 + 32] as const),
    () => top,
  );
  fireEvent.scroll(list);
  // At its start the top row is whole and unfaded.
  expect(list).not.toHaveAttribute("data-scrolled-off");
  top = 40;
  fireEvent.scroll(list);
  expect(list).toHaveAttribute("data-scrolled-off");
});

it("folded, pins the head and the foot and scrolls only the middle, under its fade (R214)", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  const middle = rail().querySelector<HTMLElement>("[data-rail-middle]");
  if (!middle) throw new Error("no middle");
  // The middle holds the day, the Work row, the records and the Chats mark; never search or the
  // account row.
  for (const name of ["Home", "Needs you", "Work", "Routines"])
    expect(within(middle).getByRole("button", { name })).toBeTruthy();
  expect(within(middle).getByRole("button", { name: /^Chats/ })).toBeTruthy();
  expect(within(middle).queryByRole("button", { name: "Search or ask" })).toBeNull();
  for (const name of ["What Atlas did", "Connectors", "Settings"])
    expect(within(middle).queryByRole("button", { name })).toBeNull();
  expect(middle).toHaveClass("overflow-y-auto");
  // Scrolled with marks beyond both edges, it fades both, as the chat list does.
  let top = 0;
  Object.defineProperty(middle, "scrollTop", { get: () => top, configurable: true });
  Object.defineProperty(middle, "clientHeight", { get: () => 200, configurable: true });
  Object.defineProperty(middle, "scrollHeight", { get: () => 400, configurable: true });
  const marks = [...middle.querySelectorAll<HTMLElement>("[data-fade-row]")];
  stubBoxes(
    middle,
    0,
    200,
    marks.map((row, n) => [row, n * 45, n * 45 + 28] as const),
    () => top,
  );
  top = 50;
  fireEvent.scroll(middle);
  expect(middle).toHaveAttribute("data-scrolled-off");
  expect(middle).toHaveAttribute("data-more");
});

it("gives a key's ring room at the rail middle's ends, and its scroll clear of the fade while the keyboard is inside it (10.13 ruling 1, 10.14)", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  const middle = rail().querySelector<HTMLElement>("[data-rail-middle]");
  if (!middle) throw new Error("no middle");
  // jsdom draws no layout, so each room is read from its class. 4 px top and foot: the ring's reach
  // (2 px off the key, 2 px wide), as the middle already gives it at its sides.
  const marks = within(middle).getByRole("button", { name: "Home" }).closest("[data-rail-pages]");
  expect(marks?.parentElement).toHaveClass("py-1");
  // A page arrival that lines a mark up at the top still lands at the scroll's start.
  expect(middle).toHaveClass("scroll-pt-1");
  // While the keyboard's place is inside the middle, a key it brings in lands clear of the fading
  // row: 32 px and the keys' 8 px margin clear the largest gap (16 px) and the next row's 24 px
  // (10.21 ruling 1); a lit mark the page brings in, with focus elsewhere, does not take it (10.14).
  const KEY_CLEAR = "[:root[data-keyboard]_&:focus-within]:scroll-py-8";
  expect(middle).toHaveClass(KEY_CLEAR);
  expect(middle).not.toHaveClass("[:root[data-keyboard]_&:focus-within]:scroll-py-6");
  expect(middle).not.toHaveClass("[:root[data-keyboard]_&]:scroll-py-8");
  // The open rail's middle wears the same fade and the same rule, and 4 px at its top for Home's
  // ring, none at its foot: its last rows, the chats, mark focus inside themselves (10.14).
  await user.click(within(rail()).getByRole("button", { name: "Expand sidebar" }));
  const open = rail().querySelector<HTMLElement>("[data-rail-open-middle]");
  expect(open).toHaveClass(KEY_CLEAR);
  expect(open).not.toHaveClass("[:root[data-keyboard]_&]:scroll-py-8");
  expect(open?.firstElementChild).toHaveClass("pt-1");
  expect(open?.firstElementChild).not.toHaveClass("py-1");
  expect(open?.firstElementChild).not.toHaveClass("pb-1");
});

// 10.17: the key that holds the keyboard's place is painted after its neighbours and the head, so
// its ring lies whole over a lit page's pill above or below it and over the head's foot. jsdom
// draws no paint order, so each line is read from its class.
const RAISE = "[:root[data-keyboard]_&:focus-visible]:z-1";
const stoppedOnce = () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "stalled-run",
    { title: "The inbox sweep stopped making progress", needs_you: true, stuck_fix: "try_again" },
    { status: "waiting", wait_reason: "stalled" },
  );
  return engine;
};

it("raises every rail key while it holds the keyboard's place, open and folded (10.17 ruling 1)", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  const keys = ["Search or ask", "Home", "Work", "Routines"];
  for (const name of keys)
    expect(within(rail()).getByRole("button", { name }), name).toHaveClass(RAISE);
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  for (const name of keys)
    expect(within(rail()).getByRole("button", { name }), `${name}, folded`).toHaveClass(RAISE);
});

it("keeps the folded count in front of a neighbour's raised ring; the open count needs no level (10.17 ruling 2)", async () => {
  const { user } = await openMainWindow({ engine: stoppedOnce() });
  const needs = () => within(rail()).getByRole("button", { name: /^Needs you, 1/ });
  await within(rail()).findByRole("button", { name: /^Needs you, 1/ });
  const open = needs().querySelector("[data-rail-badge]");
  expect(open).toHaveTextContent(/^1$/);
  expect(open).not.toHaveClass("z-2");
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  const folded = needs().querySelector("[data-rail-badge-folded]");
  expect(folded).toHaveTextContent(/^1$/);
  expect(folded).toHaveClass("z-2");
});

it("gives the home key's ring the tile's corners on the folded rail only", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  expect(within(rail()).getByRole("button", { name: "Atlas home" })).not.toHaveClass(
    "rounded-[4px]",
  );
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  expect(within(rail()).getByRole("button", { name: "Atlas home" })).toHaveClass("rounded-[4px]");
});

// 10.21: the fade is one fading row. jsdom draws no layout, so each box is stubbed: a box (the
// scrolling part) and its rows, whose tops move up as the box scrolls.
type Row = readonly [HTMLElement, number, number];
const rect = (top: number, bottom: number) =>
  ({ top, bottom, height: bottom - top, left: 0, right: 64, width: 64, x: 0, y: top }) as DOMRect;
function stubBoxes(
  box: HTMLElement,
  top: number,
  foot: number | (() => number),
  rows: readonly Row[],
  scroll: () => number,
) {
  const real = Element.prototype.getBoundingClientRect;
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    if (this === box) return rect(top, typeof foot === "function" ? foot() : foot);
    const row = rows.find(([element]) => element === this);
    if (row) return rect(row[1] - scroll(), row[2] - scroll());
    return real.call(this);
  });
}
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete document.documentElement.dataset.keyboard;
});

/** A FadeScroll holding `names` as rows at the given boxes (in px down the content), `foot` px
 * tall, its content `end` px tall; scrollTop is real and moves the rows. */
function fadeBox(
  foot: number,
  rows: readonly (readonly [string, number, number])[],
  end: number,
  keepClear?: string,
  lit?: string,
) {
  const observed: ResizeObserverCallback[] = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: ResizeObserverCallback) {
        observed.push(callback);
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  render(
    <FadeScroll data-test-box="" keepClear={keepClear}>
      <div>
        {rows.map(([name]) => (
          <button
            key={name}
            type="button"
            data-fade-row=""
            aria-current={name === lit ? "page" : undefined}
          >
            {name}
          </button>
        ))}
      </div>
    </FadeScroll>,
  );
  const box = document.querySelector<HTMLElement>("[data-test-box]");
  if (!box) throw new Error("no box");
  let top = 0;
  let room = foot;
  Object.defineProperty(box, "scrollTop", {
    get: () => top,
    set: (value: number) => {
      top = Math.max(0, Math.min(value, end - room));
    },
    configurable: true,
  });
  Object.defineProperty(box, "clientHeight", { get: () => room, configurable: true });
  Object.defineProperty(box, "scrollHeight", { get: () => end, configurable: true });
  const elements = rows.map(
    ([name, a, b]) => [screen.getByRole("button", { name }), a, b] as const,
  );
  stubBoxes(
    box,
    0,
    () => room,
    elements,
    () => top,
  );
  const row = (name: string) => screen.getByRole("button", { name });
  const fade = () =>
    ["--fade-top", "--fade-top-end", "--fade-foot-start", "--fade-foot"].map((name) =>
      box.style.getPropertyValue(name),
    );
  const resize = () => observed.forEach((callback) => callback([], {} as ResizeObserver));
  /** The box made `to` px tall, and its ResizeObserver told. */
  const resizeTo = (to: number) => {
    room = to;
    top = Math.max(0, Math.min(top, end - room));
    resize();
  };
  return { box, row, fade, resize, resizeTo, scrolled: () => top };
}

/** The ruled folded middle at 560 (10.21 ruling 2): 256 px of room, 28 px rows 2 px apart, 6 px
 * between groups, 4 px of room at the top. */
const FOLDED_560 = [
  ["Home", 4, 32],
  ["Needs you", 34, 62],
  ["Make", 68, 96],
  ["Sales", 98, 126],
  ["Marketing", 128, 156],
  ["Finance", 158, 186],
  ["Operations", 188, 216],
  ["Calendar", 222, 250],
  ["Rolodex", 252, 280],
  ["Routines", 282, 310],
  ["Chats", 316, 344],
] as const;

describe("the fade is one fading row (10.21 ruling 1, F2)", () => {
  it("folded at 560: Calendar fades from its top, nothing is drawn under it, the rows past it take no pointer", () => {
    const { box, row, fade } = fadeBox(256, FOLDED_560, 348);
    fireEvent.scroll(box);
    expect(box).toHaveAttribute("data-fade-scroll");
    expect(box).toHaveAttribute("data-more");
    expect(box).not.toHaveAttribute("data-scrolled-off");
    expect(row("Calendar")).toHaveAttribute("data-fade-peek", "foot");
    // 10.22 C2: the fade starts a ring's reach (4 px) under the fading row's top.
    expect(fade()).toEqual(["0px", "0px", "226px", "246px"]);
    for (const name of ["Rolodex", "Routines", "Chats"])
      expect(row(name), name).toHaveAttribute("data-fade-out");
    for (const name of ["Home", "Operations", "Calendar"]) {
      expect(row(name), name).not.toHaveAttribute("data-fade-out");
      expect(row(name), name).not.toHaveAttribute("data-fade-out-outer");
    }
    expect(box).toHaveClass(
      "[&_[data-fade-out]]:pointer-events-none",
      "[&_[data-fade-out-outer]]:pointer-events-none",
    );
    // The three old mask strings are gone; the mask reads the four properties.
    expect(box.className).not.toMatch(/calc\(100%-24px\)/);
    expect(box.className).toMatch(/var\(--fade-foot-start\)/);
  });

  it("open at 570: Rolodex fades with 22 px of it in the box", () => {
    const open = [
      ["Home", 4, 33],
      ["Needs you", 33, 62],
      ["Make", 74, 103],
      ["Sales", 103, 132],
      ["Marketing", 132, 161],
      ["Finance", 161, 190],
      ["Operations", 190, 219],
      ["Calendar", 231, 260],
      ["Rolodex", 260, 289],
      ["Routines", 289, 318],
      ["New chat", 334, 362],
    ] as const;
    const { box, row, fade } = fadeBox(282, open, 380);
    fireEvent.scroll(box);
    expect(row("Rolodex")).toHaveAttribute("data-fade-peek", "foot");
    expect(row("Calendar")).not.toHaveAttribute("data-fade-peek");
    expect(fade()).toEqual(["0px", "0px", "264px", "282px"]);
  });

  it("draws no fade where only padding is below", () => {
    const { box, row, fade } = fadeBox(
      100,
      [
        ["A", 4, 32],
        ["B", 34, 62],
        ["C", 64, 92],
      ],
      104,
    );
    fireEvent.scroll(box);
    expect(box).not.toHaveAttribute("data-more");
    // 10.22 C1: a box with nothing beyond either edge carries no mask at all; the mask is held
    // under the two attributes only.
    const classes = box.className.split(" ");
    expect(classes.filter((c) => c.startsWith("[mask-image:"))).toEqual([]);
    expect(classes.filter((c) => c.startsWith("[&[data-more]]:[mask-image:"))).toHaveLength(1);
    expect(classes.filter((c) => c.startsWith("[&[data-scrolled-off]]:[mask-image:"))).toHaveLength(
      1,
    );
    expect(fade()).toEqual(["0px", "0px", "100%", "100%"]);
    for (const name of ["A", "B", "C"]) expect(row(name)).not.toHaveAttribute("data-fade-peek");
  });

  it("mirrors at the top: the highest row whose last 22 px fit fades, its count not drawn", () => {
    const { box, row, fade } = fadeBox(256, FOLDED_560, 348);
    box.scrollTop = 20;
    fireEvent.scroll(box);
    // Home is hidden (to 12), Needs you shows 42 px from 14: its last 22 fit.
    expect(box).toHaveAttribute("data-scrolled-off");
    expect(row("Needs you")).toHaveAttribute("data-fade-peek", "top");
    expect(fade().slice(0, 2)).toEqual(["18px", "38px"]);
    expect(row("Home")).toHaveAttribute("data-fade-out");
  });

  it("follows a list that scrolls inside it: the open middle's fade moves with the chats' own scroll", () => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    const chats = ["c1", "c2", "c3", "c4", "c5", "c6"];
    render(
      <FadeScroll data-test-box="">
        <div>
          <button type="button" data-fade-row="">
            Home
          </button>
          <FadeScroll data-test-chats="">
            <div>
              {chats.map((name) => (
                <button key={name} type="button" data-fade-row="">
                  {name}
                </button>
              ))}
            </div>
          </FadeScroll>
        </div>
      </FadeScroll>,
    );
    const middle = document.querySelector<HTMLElement>("[data-test-box]");
    const list = document.querySelector<HTMLElement>("[data-test-chats]");
    if (!middle || !list) throw new Error("no boxes");
    let listTop = 0;
    Object.defineProperty(list, "scrollTop", {
      get: () => listTop,
      set: (value: number) => {
        listTop = value;
      },
      configurable: true,
    });
    // The middle is 100 px tall and does not scroll here; the chats' box sits from 60 to 140 in
    // it, 28 px rows from 60 down its own content.
    const row = (name: string) => screen.getByRole("button", { name });
    const real = Element.prototype.getBoundingClientRect;
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (
      this: Element,
    ) {
      if (this === middle) return rect(0, 100);
      if (this === list) return rect(60, 140);
      if (this === row("Home")) return rect(4, 30);
      const at = chats.findIndex((name) => this === row(name));
      if (at >= 0) return rect(60 + 28 * at - listTop, 88 + 28 * at - listTop);
      return real.call(this);
    });
    fireEvent.scroll(middle);
    expect(row("c1")).toHaveAttribute("data-fade-peek", "foot");
    expect(row("c2")).toHaveAttribute("data-fade-out-outer");
    // A person scrolls the chats 10 px: c2, from 78, now has 22 px in the middle and is its
    // fading row, drawn and pressable; c3, from 106, is past the fade's end.
    list.scrollTop = 10;
    fireEvent.scroll(list);
    // (The chats' own top fade, on now, marks c2 too.)
    expect(row("c2")).toHaveAttribute("data-fade-peek");
    expect(row("c2")).not.toHaveAttribute("data-fade-out-outer");
    expect(
      ["--fade-foot-start", "--fade-foot"].map((name) => middle.style.getPropertyValue(name)),
    ).toEqual(["82px", "100px"]);
    expect(row("c3")).toHaveAttribute("data-fade-out-outer");
  });

  // The engine lists chats by last activity, so a reply in an older chat moves its row to the top:
  // React moves the row's node, and the box neither resizes nor scrolls.
  it("follows its rows when they are reordered, with no resize and no scroll", async () => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    const List = ({ order }: { order: readonly string[] }) => (
      <FadeScroll data-test-box="">
        <div>
          {order.map((name) => (
            <button key={name} type="button" data-fade-row="">
              {name}
            </button>
          ))}
        </div>
      </FadeScroll>
    );
    const { rerender } = render(<List order={["A", "B", "C", "D", "E"]} />);
    const box = document.querySelector<HTMLElement>("[data-test-box]");
    if (!box) throw new Error("no box");
    // 100 px of room, 28 px rows 2 px apart, each drawn where it stands in the list.
    const real = Element.prototype.getBoundingClientRect;
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (
      this: Element,
    ) {
      if (this === box) return rect(0, 100);
      const at = [...box.querySelectorAll("[data-fade-row]")].indexOf(this);
      if (at >= 0) return rect(at * 30, at * 30 + 28);
      return real.call(this);
    });
    const row = (name: string) => screen.getByRole("button", { name });
    fireEvent.scroll(box);
    expect(row("C")).toHaveAttribute("data-fade-peek", "foot");
    expect(row("E")).toHaveAttribute("data-fade-out");
    rerender(<List order={["E", "A", "B", "C", "D"]} />);
    await waitFor(() => expect(row("E")).not.toHaveAttribute("data-fade-out"));
    expect(row("E")).not.toHaveAttribute("data-fade-peek");
    expect(row("B")).toHaveAttribute("data-fade-peek", "foot");
    expect(row("C")).not.toHaveAttribute("data-fade-peek");
    expect(row("C")).toHaveAttribute("data-fade-out");
    expect(row("D")).toHaveAttribute("data-fade-out");
  });
});

describe("the lit row is brought clear (10.21 ruling 1, F2 bringClear)", () => {
  it("does nothing when the row is whole and not a fading row", () => {
    const { box, row } = fadeBox(256, FOLDED_560, 348);
    bringClear(box, row("Operations"));
    expect(box.scrollTop).toBe(0);
  });

  it("scrolls the least that leaves the fading lit row whole above the next one fading", () => {
    const { box, row } = fadeBox(256, FOLDED_560, 348);
    // Calendar is the fading row at scroll 0: Rolodex's top + 24 goes to the foot.
    bringClear(box, row("Calendar"));
    expect(box.scrollTop).toBe(20);
    fireEvent.scroll(box);
    expect(row("Calendar")).not.toHaveAttribute("data-fade-peek");
    expect(row("Rolodex")).toHaveAttribute("data-fade-peek", "foot");
  });

  it("goes to the end when less than 24 px of scroll would be left", () => {
    const { box, row } = fadeBox(256, FOLDED_560, 348);
    bringClear(box, row("Routines"));
    expect(box.scrollTop).toBe(92);
  });

  it("goes up the least, and to 0 at the start", () => {
    const { box, row } = fadeBox(256, FOLDED_560, 348);
    box.scrollTop = 92;
    bringClear(box, row("Needs you"));
    expect(box.scrollTop).toBe(0);
    box.scrollTop = 92;
    bringClear(box, row("Sales"));
    // Make's foot - 24 at the box's top.
    expect(box.scrollTop).toBe(72);
  });

  it("after a resize, keeps the lit row clear (keepClear), never on a scroll", () => {
    const { box, resize, scrolled } = fadeBox(
      256,
      FOLDED_560,
      348,
      '[aria-current="page"]',
      "Calendar",
    );
    fireEvent.scroll(box);
    expect(scrolled()).toBe(0);
    resize();
    expect(scrolled()).toBe(20);
  });

  it("after a resize, leaves the scroll where the keyboard put it while its place is inside", () => {
    const { box, row, resize, scrolled } = fadeBox(
      256,
      FOLDED_560,
      348,
      '[aria-current="page"]',
      "Calendar",
    );
    document.documentElement.dataset.keyboard = "";
    row("Home").focus();
    resize();
    expect(scrolled()).toBe(0);
    expect(box.contains(document.activeElement)).toBe(true);
  });

  // 10.22 C3: a scroll the rail made does not outlive its reason on a resize.
  it("a window made taller goes back to the top once the lit row is whole there", () => {
    const { resize, resizeTo, scrolled } = fadeBox(
      256,
      FOLDED_560,
      348,
      '[aria-current="page"]',
      "Calendar",
    );
    resize();
    expect(scrolled()).toBe(20);
    // 300 px of room: at scroll 0 Calendar (222 to 250) is whole and Rolodex is the fading row.
    resizeTo(300);
    expect(scrolled()).toBe(0);
  });

  // 10.22 addendum, C3a: the browser pulls a scroll the rail made at the list's end back to the
  // shrinking end as the box grows; it is still the rail's.
  it("a window made taller goes back to the top from the list's end too", () => {
    const { resize, resizeTo, scrolled } = fadeBox(
      256,
      FOLDED_560,
      348,
      '[aria-current="page"]',
      "Routines",
    );
    resize();
    // The end rule: Routines is hidden and less than one fading row would stay past it.
    expect(scrolled()).toBe(92);
    // 340 px of room: the end is now 8, so the scroll is pulled back to 8, not the kept 92; at
    // scroll 0 Routines (282 to 310) is whole and Chats is the fading row.
    resizeTo(340);
    expect(scrolled()).toBe(0);
  });

  it("leaves a scroll the rail did not make on a resize", () => {
    const { box, resizeTo, scrolled } = fadeBox(
      256,
      FOLDED_560,
      348,
      '[aria-current="page"]',
      "Calendar",
    );
    box.scrollTop = 12;
    resizeTo(300);
    expect(scrolled()).toBe(12);
  });
});

it("names the rail's rows for the fade, and the folded Chats mark while it is here (F1)", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme renewal");
  const { user } = await openMainWindow({ engine });
  for (const name of ["Search or ask", "Home", "Work", "Routines"])
    expect(within(rail()).getByRole("button", { name }), name).toHaveAttribute("data-fade-row", "");
  expect(within(rail()).getByRole("button", { name: "Start a new chat" })).toHaveAttribute(
    "data-fade-row",
    "",
  );
  const acme = await within(rail()).findByRole("button", { name: "Acme renewal" });
  expect(acme).toHaveAttribute("data-fade-row", "");
  await user.click(acme);
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  const mark = within(rail()).getByRole("button", { name: /^Chats/ });
  expect(mark).toHaveAttribute("data-fade-row", "");
  expect(mark).toHaveAttribute("data-rail-here", "");
  await user.click(within(rail()).getByRole("button", { name: "Home" }));
  expect(within(rail()).getByRole("button", { name: /^Chats/ })).not.toHaveAttribute(
    "data-rail-here",
  );
});

it("draws a count whole or not at all: a fading row's count is not drawn (F4)", async () => {
  const { user } = await openMainWindow({ engine: stoppedOnce() });
  await within(rail()).findByRole("button", { name: /^Needs you, 1/ });
  const PEEK = "[[data-fade-peek]_&]:invisible";
  const needs = () => within(rail()).getByRole("button", { name: /^Needs you, 1/ });
  expect(needs().querySelector("[data-rail-badge]")).toHaveClass(PEEK);
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  expect(needs().querySelector("[data-rail-badge-folded]")).toHaveClass(PEEK);
});

// 10.21 ruling 2 and 3: the folded rail is the open rail without its words; the fold key stands first
// in the folded foot; a pointer press on it leaves a shield where it was until the pointer leaves.
describe("the fold (10.21 G1 to G6)", () => {
  const foldKey = () => rail().querySelector<HTMLElement>("[data-rail-fold-key]");
  const shield = () => document.querySelector("[data-rail-fold-shield]");

  it("folded rows carry the open rows' heights", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    const sizes = (name: string) =>
      within(rail())
        .getByRole("button", { name })
        .className.split(" ")
        .filter((c) => /^(\[@media\(max-height:760px\)\]:)?h-/.test(c));
    const open = ["Home", "Routines", "Work", "Search or ask"].map(sizes);
    expect(open[0]).toEqual(["h-[31px]", "[@media(max-height:760px)]:h-[29px]"]);
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    expect(["Home", "Routines", "Work", "Search or ask"].map(sizes)).toEqual(open);
    const chats = within(rail()).getByRole("button", { name: /^Chats/ });
    expect(chats).toHaveClass("h-[31px]", "[@media(max-height:760px)]:h-[29px]");
    for (const name of ["Today", "Records"])
      expect(within(rail()).getByRole("group", { name })).toHaveClass(SHORT_OPEN_ROWS);
    expect(rail().querySelector("[data-rail-pages]")).toHaveClass(SHORT_OPEN_ROWS);
    expect(rail().querySelector("[data-rail-foot]")).toHaveClass(SHORT_OPEN_ROWS);
  });

  it("folded, the head is the open head's box and holds Atlas home and no fold key; the fold key is first in the foot", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine(), platform: "darwin" });
    const brand = () => rail().querySelector<HTMLElement>("[data-rail-brand]");
    expect(brand()?.contains(foldKey())).toBe(true);
    expect(
      rail().querySelector("[data-rail-foot]")?.querySelector("[data-rail-fold-key]"),
    ).toBeNull();
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    expect(brand()?.parentElement).toHaveClass("pt-[49px]");
    expect(brand()?.parentElement).not.toHaveClass("pt-12");
    expect(brand()).toHaveClass("h-11", "justify-center", "px-0");
    expect(brand()).not.toHaveClass("flex-col");
    expect(within(brand() as HTMLElement).getByRole("button", { name: "Atlas home" })).toBeTruthy();
    expect(brand()?.querySelector("[data-rail-fold-key]")).toBeNull();
    const foot = rail().querySelector<HTMLElement>("[data-rail-foot]");
    expect(foot?.firstElementChild).toBe(foldKey());
    expect(foldKey()).toHaveAccessibleName("Expand sidebar");
    expect(foldKey()).toHaveClass("self-center");
  });

  it("a pointer press leaves a shield at the key's box until the pointer leaves it", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    fireEvent.click(foldKey() as HTMLElement, { detail: 1 });
    expect(within(rail()).getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
    const kept = shield();
    expect(kept).not.toBeNull();
    expect(kept).toHaveAttribute("aria-hidden", "true");
    expect(kept).toHaveClass("no-drag", "fixed", "z-60");
    fireEvent.pointerLeave(kept as Element);
    expect(shield()).toBeNull();
  });

  // A quick press and flick away: the pointer is gone before the shield is drawn, so the shield
  // never has the pointer over it and is never told it left.
  it("drops the shield once the pointer moves outside its box, though it never came over it", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    vi.spyOn(foldKey() as HTMLElement, "getBoundingClientRect").mockReturnValue(rect(615, 643));
    fireEvent.click(foldKey() as HTMLElement, { detail: 1 });
    expect(shield()).not.toBeNull();
    fireEvent.pointerMove(window, { clientX: 32, clientY: 629 });
    expect(shield()).not.toBeNull();
    fireEvent.pointerMove(window, { clientX: 700, clientY: 300 });
    expect(shield()).toBeNull();
  });

  it("a press that is not the pointer's makes no shield and keeps the keyboard on the key, both ways", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    for (const now of ["Expand sidebar", "Collapse sidebar"]) {
      (foldKey() as HTMLElement).focus();
      fireEvent.click(foldKey() as HTMLElement, { detail: 0 });
      expect(shield()).toBeNull();
      await waitFor(() => expect(document.activeElement).toBe(foldKey()));
      expect(foldKey()).toHaveAccessibleName(now);
    }
  });
});
