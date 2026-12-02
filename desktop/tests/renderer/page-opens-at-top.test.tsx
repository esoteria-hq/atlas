// A page you open starts at its top, with its title in view; a page you come back to returns to
// where you left it (Akash's ruling 2, in Fable's form R1 to R7, FABLE-CRITERIA item 3). The
// window has one `main` for every page, so before this rule a page opened from a scrolled page
// arrived at that page's scroll, cut to its own height (Sales after Connectors at 840x560: 790.5,
// its title at -774.5). The fake main below cuts its scroll to the drawn page's height as a
// browser does, so a test sees the scroll a person would.
import { useStore } from "@nanostores/react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { atom, type WritableAtom } from "nanostores";
import { type ReactNode, type RefObject, useLayoutEffect, useRef, useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { comeBackByKey, comingBack, useKeepPlace } from "../../src/renderer/app/shell/keep-place";
import {
  back,
  navigate,
  navInit,
  type NavState,
  swipeForward,
} from "../../src/renderer/app/shell/nav-stack";
import type { Section } from "../../src/renderer/app/shell/nav";
import { ROVING_ROW, useRovingList } from "../../src/renderer/components/use-roving-list";
import { ROW_CLEAR_PX } from "../../src/renderer/lib/scroll-into-view";
import { useStartingScroll } from "../../src/renderer/lib/starting-scroll";
import { nextFrame } from "../../src/renderer/lib/timers";

/** The pane main shows at 840x560. */
const SEEN = 495;
const HEAD = 40;
const box = (top: number, height: number) =>
  ({ top, bottom: top + height, height, left: 0, right: 800, width: 800, x: 0, y: top }) as DOMRect;

/** Where each of the Rolodex's rows sits in its content, px from its top. */
const ROW_AT: Record<string, number> = { "Ana Ruiz": 470, "Nina Patel": 520 };

/** What each test's pages do as they arrive, set before the walk. */
const world = {
  /** Where the Calendar's open meeting sits in its content, px from its top. */
  headAt: 300,
  /** The scroll main stood at when the arriving page's first layout ran. */
  firstLayout: [] as number[],
  /** Heights the arriving page draws, in turn, one per `grow()`. */
  heights: [] as number[],
  /** A page that sets its own scroll as it arrives (R3). */
  own: null as null | ((main: HTMLElement) => void),
  /** A Rolodex row no longer listed (the person forgotten while their page was open). */
  gone: null as string | null,
};
let grow: () => void = () => undefined;

function Sheet({
  title,
  height,
  children,
}: {
  title: string;
  height: number;
  children?: ReactNode;
}) {
  return (
    <div data-height={height}>
      <h1>{title}</h1>
      {children}
    </div>
  );
}

/** A page that draws a frame of each height in `world.heights`, one more each `grow()`. */
function Growing({ title }: { title: string }) {
  const [at, setAt] = useState(0);
  useLayoutEffect(() => {
    grow = () => setAt((was) => was + 1);
  }, []);
  return (
    <Sheet title={title} height={world.heights[Math.min(at, world.heights.length - 1)] ?? SEEN} />
  );
}

/** Notes main's scroll at the arriving page's first layout: what its first paint would show. */
function Arriving({ children }: { children: ReactNode }) {
  useLayoutEffect(() => {
    const main = document.querySelector("main");
    if (main) world.firstLayout.push(main.scrollTop);
  }, []);
  useLayoutEffect(() => {
    const main = document.querySelector("main");
    if (main && world.own) world.own(main);
  }, []);
  return <>{children}</>;
}

function Rows() {
  const rows = useRovingList<HTMLUListElement>();
  return (
    <ul aria-label="People" ref={rows.ref} onKeyDown={rows.onKeyDown} onFocus={rows.onFocus}>
      {Object.keys(ROW_AT)
        .filter((name) => name !== world.gone)
        .map((name) => (
          <li key={name} data-list-key={name}>
            <button type="button" {...ROVING_ROW}>
              {name}
            </button>
          </li>
        ))}
    </ul>
  );
}

const PAGES: Partial<Record<Section, () => ReactNode>> = {
  home: () => <Sheet title="Home" height={SEEN} />,
  connectors: () => <Sheet title="Connectors" height={1452} />,
  approvals: () => <Growing title="Needs you" />,
  rolodex: () => (
    <Sheet title="Rolodex" height={590}>
      <Rows />
    </Sheet>
  ),
  person: () => <Sheet title="Nina Patel" height={900} />,
  calendar: () => (
    <Sheet title="Calendar" height={577}>
      <div data-list-key="mtg-acme">
        <button type="button" className="meeting-head">
          Acme pilot sync
        </button>
        <button type="button">Open the meeting</button>
      </div>
    </Sheet>
  ),
  meeting: () => <Growing title="Acme pilot sync" />,
  trail: () => <Sheet title="What Atlas did" height={1400} />,
};

/** As Shell draws it: first in main, ahead of the page. */
function StartingScroll({ main, visit }: { main: RefObject<HTMLElement | null>; visit: number }) {
  useStartingScroll(main, visit);
  return null;
}

function Window({ $nav }: { $nav: WritableAtom<NavState> }) {
  const main = useRef<HTMLElement>(null);
  useKeepPlace(main, $nav);
  const { section, visit } = useStore($nav);
  return (
    <>
      <nav aria-label="Atlas">
        <button type="button">Needs you</button>
      </nav>
      <main ref={main} tabIndex={-1}>
        <StartingScroll main={main} visit={visit} />
        <Arriving key={section === "trail" ? section : visit}>{PAGES[section]?.()}</Arriving>
      </main>
    </>
  );
}

/** Lays main out as a browser does: its scroll is cut to the drawn page's height, and the open
 * meeting's head stands where the scroll puts it. */
function layOut() {
  const main = screen.getByRole("main");
  let scroll = 0;
  // The drawn page's height, or further down where an element placed absolutely in main ends.
  const height = () =>
    Math.max(
      Number(main.querySelector<HTMLElement>("[data-height]")?.dataset.height ?? SEEN),
      ...[...main.children].flatMap((child) =>
        child instanceof HTMLElement && child.style.position === "absolute"
          ? [parseFloat(child.style.top) + (parseFloat(child.style.height) || 0)]
          : [],
      ),
    );
  const cut = () => (scroll = Math.max(0, Math.min(scroll, height() - SEEN)));
  Object.defineProperties(main, {
    scrollTop: {
      configurable: true,
      get: cut,
      set: (top: number) => {
        scroll = top;
        cut();
      },
    },
    scrollHeight: { configurable: true, get: height },
    clientHeight: { configurable: true, get: () => SEEN },
  });
  main.getBoundingClientRect = () => box(0, SEEN);
  const drawn = HTMLElement.prototype.getBoundingClientRect;
  HTMLElement.prototype.getBoundingClientRect = function (this: HTMLElement) {
    if (this.matches(".meeting-head")) return box(world.headAt - cut(), HEAD);
    const row = ROW_AT[this.textContent ?? ""];
    if (row !== undefined && this.matches("[data-roving]")) return box(row - cut(), HEAD);
    return drawn.call(this);
  };
  return {
    main,
    scroll: cut,
    restore: () => (HTMLElement.prototype.getBoundingClientRect = drawn),
  };
}

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
const frames = async (n = 3) => {
  for (let i = 0; i < n; i++) await frame();
};
const key = (name: string) => screen.getByRole("button", { name });

let laid: ReturnType<typeof layOut> | null = null;
function open(section: Section = "home") {
  const $nav = atom<NavState>(navInit(section));
  render(<Window $nav={$nav} />);
  laid = layOut();
  const go = (next: Section, id?: string) =>
    act(() => $nav.set(navigate($nav.get(), next, { id })));
  const goBack = (how: "key" | "pointer" = "key") => {
    const move = () => $nav.set(back($nav.get(), "home"));
    act(() => (how === "key" ? comeBackByKey(move) : move()));
  };
  return { $nav, page: laid, go, goBack };
}

afterEach(() => {
  laid?.restore();
  laid = null;
  world.headAt = 300;
  world.firstLayout = [];
  world.heights = [];
  world.own = null;
  world.gone = null;
  delete document.documentElement.dataset.keyboard;
});

describe("a page you open starts at its top (R1, R2)", () => {
  it("opened by a rail key from a page scrolled to its end: scroll 0 before its first paint, before the focus call, and at rest", async () => {
    world.heights = [1316];
    const { page, go } = open("connectors");
    await frames();
    page.main.scrollTop = 957;
    const atFocus: number[] = [];
    const focus = page.main.focus.bind(page.main);
    page.main.focus = (options) => {
      atFocus.push(page.main.scrollTop);
      focus(options);
    };
    act(() => key("Needs you").focus());
    world.firstLayout = [];
    go("approvals");
    await frames();
    expect(world.firstLayout).toEqual([0]);
    expect(atFocus).toEqual([0]);
    expect(page.scroll()).toBe(0);
  });

  it("a page that draws a waiting frame first is still at its top after its full draw", async () => {
    // A waiting frame taller than the pane, then the whole page, as Sales first draws 1285 tall
    // and then 1556 (DIAGNOSE-COMEBACK-ORDER, correction (c)).
    world.heights = [1014, 1316];
    const { page, go } = open("connectors");
    await frames();
    page.main.scrollTop = 957;
    world.firstLayout = [];
    go("approvals");
    await frames();
    expect(page.scroll()).toBe(0);
    act(() => grow());
    await frames();
    expect(world.firstLayout).toEqual([0]);
    expect(page.scroll()).toBe(0);
  });

  it("a page opened by a rail key after going back from it starts at its top, not where it was left", async () => {
    world.heights = [1316];
    const { page, go, goBack } = open("connectors");
    await frames();
    go("approvals");
    await frames();
    page.main.scrollTop = 700;
    goBack("key");
    await frames();
    world.firstLayout = [];
    go("approvals");
    await frames();
    expect(world.firstLayout).toEqual([0]);
    expect(page.scroll()).toBe(0);
  });

  it("a record opened from a list scrolled to 95 arrives at 0; Command-[ gives the list back at 95 (Rule C.6, unchanged)", async () => {
    const { page, go, goBack } = open("rolodex");
    await frames();
    act(() => key("Nina Patel").focus());
    page.main.scrollTop = 95;
    world.firstLayout = [];
    go("person", "nina");
    await frames();
    expect(world.firstLayout).toEqual([0]);
    expect(page.scroll()).toBe(0);
    goBack("key");
    await frames();
    expect(page.scroll()).toBe(95);
    expect(document.activeElement).toBe(key("Nina Patel"));
  });
});

describe("a page you come back to returns to where you left it (R4, R5, R6)", () => {
  /** Calendar left at 82 for its meeting (opened by pointer: no row noted), the meeting settling
   * at its own scroll, then back by Command-[ or Escape up the meeting's crumb. */
  async function meetingWalk(
    walk: { go: (section: Section, id?: string) => void; $nav: WritableAtom<NavState> },
    how: "history" | "crumb",
  ) {
    const { go, $nav } = walk;
    go("calendar");
    await frames();
    if (laid) laid.main.scrollTop = 82;
    fireEvent.pointerDown(key("Open the meeting"));
    act(() => key("Open the meeting").focus());
    world.heights = [547, 502];
    go("meeting", "mtg-acme");
    await frames();
    act(() => grow());
    await frames();
    if (how === "history") {
      act(() => comeBackByKey(() => $nav.set(back($nav.get(), "home"))));
    } else {
      act(() =>
        comeBackByKey(() =>
          comingBack({ section: "calendar", id: "mtg-acme" }, () =>
            $nav.set(navigate($nav.get(), "calendar", { id: "mtg-acme" })),
          ),
        ),
      );
    }
    await frames();
  }

  it.each(["history", "crumb"] as const)(
    "Calendar comes back from its meeting (%s) at the scroll it was left at, first and after another walk, the head whole",
    async (how) => {
      const walk = open("home");
      await meetingWalk(walk, how);
      const first = walk.page.scroll();
      await meetingWalk(walk, how);
      const after = walk.page.scroll();
      expect([first, after]).toEqual([82, 82]);
      const head = key("Acme pilot sync").getBoundingClientRect();
      expect(head.top).toBeGreaterThanOrEqual(0);
      expect(head.bottom).toBeLessThanOrEqual(SEEN);
    },
  );

  it("up the meeting's crumb, Calendar comes back where it was just left, not where an earlier come-back up that crumb was left", async () => {
    const walk = open("home");
    await meetingWalk(walk, "crumb");
    walk.page.main.scrollTop = 0;
    await meetingWalk(walk, "crumb");
    expect(walk.page.scroll()).toBe(82);
  });

  it("a come-back with no row noted returns to the scroll its page was left at", async () => {
    world.heights = [1316];
    const { page, go, goBack } = open("connectors");
    await frames();
    page.main.scrollTop = 957;
    go("approvals");
    await frames();
    page.main.scrollTop = 200;
    goBack("pointer");
    await frames();
    expect(page.scroll()).toBe(957);
  });

  it("forward (Command-]) to a page gone back from returns to the scroll it was left at", async () => {
    world.heights = [1316];
    const { $nav, page, go, goBack } = open("connectors");
    await frames();
    go("approvals");
    await frames();
    page.main.scrollTop = 700;
    goBack("key");
    await frames();
    act(() => comeBackByKey(() => $nav.set(swipeForward($nav.get()))));
    await frames();
    expect(page.scroll()).toBe(700);
  });

  /** The Rolodex left at 40 on Ana Ruiz's row for Nina Patel's page, which is scrolled to 300. */
  async function leaveTheList() {
    const walk = open("rolodex");
    await frames();
    act(() => key("Ana Ruiz").focus());
    walk.page.main.scrollTop = 40;
    walk.go("person", "nina");
    await frames();
    walk.page.main.scrollTop = 300;
    world.firstLayout = [];
    return walk;
  }

  it("a come-back with its row noted is drawn first at the scroll it was left at, not the last page's", async () => {
    const { page, goBack } = await leaveTheList();
    goBack("key");
    await frames();
    expect(world.firstLayout).toEqual([40]);
    expect(page.scroll()).toBe(40);
    expect(document.activeElement).toBe(key("Ana Ruiz"));
  });

  it("a come-back whose noted row is no longer listed still returns to the scroll its page was left at", async () => {
    const { page, goBack } = await leaveTheList();
    world.gone = "Ana Ruiz";
    goBack("key");
    await frames();
    expect(page.scroll()).toBe(40);
  });

  it("where the place given back is not whole at the scroll left, the least move makes it whole with 12 px clear (R6)", async () => {
    world.headAt = 520;
    const walk = open("home");
    walk.go("calendar");
    await frames();
    fireEvent.pointerDown(key("Open the meeting"));
    act(() => key("Open the meeting").focus());
    world.heights = [502];
    walk.go("meeting", "mtg-acme");
    await frames();
    walk.goBack("pointer");
    await frames();
    expect(walk.page.scroll()).toBe(520 + HEAD + ROW_CLEAR_PX - SEEN);
  });

  it("a page still growing as it comes back takes the scroll left once more when its height first changes", async () => {
    world.heights = [1316];
    const { page, go, goBack } = open("approvals");
    await frames();
    page.main.scrollTop = 700;
    go("connectors");
    await frames();
    world.heights = [900, 1316];
    goBack("pointer");
    await frames();
    expect(page.scroll()).toBe(900 - SEEN);
    act(() => grow());
    await frames();
    expect(page.scroll()).toBe(700);
  });

  it("a page drawn whole as it comes back, then shorter for a moment as it lays itself out again before its first paint, still comes back to the scroll it was left at", async () => {
    world.heights = [1316];
    const { page, go, goBack } = open("approvals");
    await frames();
    page.main.scrollTop = 821;
    go("connectors");
    await frames();
    // Needs you in the real app at 1280x800: whole at its first layout, 1244 for a moment as it
    // lays itself out again with a read of the scroll between, then whole.
    world.own = (main) => {
      const sheet = main.querySelector<HTMLElement>("[data-height]");
      if (!sheet) return;
      sheet.dataset.height = "1244";
      expect(main.scrollTop).toBeGreaterThan(0);
      sheet.dataset.height = "1316";
    };
    goBack("pointer");
    await frames();
    expect(page.scroll()).toBe(821);
  });

  it("a page that settles shorter above the rows in view as it comes back still comes back to the scroll it was left at, not where the browser's scroll anchoring moves it", async () => {
    world.heights = [1282];
    const { page, go, goBack } = open("approvals");
    await frames();
    page.main.scrollTop = 547;
    go("connectors");
    await frames();
    // Needs you by Forward in the real app at 1280x800: its first layout 38 px taller above the
    // rows in view, then settled. A browser keeps the rows in view still as content above them
    // shrinks, moving the scroll with it, unless the pane's overflow-anchor is none.
    world.own = (main) => {
      if (getComputedStyle(main).getPropertyValue("overflow-anchor") !== "none")
        main.scrollTop -= 38;
    };
    goBack("pointer");
    await frames();
    expect(page.scroll()).toBe(547);
  });

  it.each([
    ["a key pressed", () => fireEvent.keyDown(window, { key: "ArrowDown" })],
    ["the wheel turned", () => fireEvent.wheel(window, { deltaY: 40 })],
  ] as const)(
    "a page still growing as it comes back keeps where the person put it once %s",
    async (_, touch) => {
      world.heights = [1316];
      const { page, go, goBack } = open("approvals");
      await frames();
      page.main.scrollTop = 700;
      go("connectors");
      await frames();
      world.heights = [900, 1316];
      goBack("pointer");
      await frames();
      act(() => touch());
      act(() => grow());
      await frames();
      expect(page.scroll()).toBe(900 - SEEN);
    },
  );
});

describe("what already sets its own scroll keeps it (R3, R7)", () => {
  it("a page that scrolls itself as it arrives (a chat holding its end) rests where it put itself", async () => {
    world.heights = [1316];
    world.own = (main) => {
      main.scrollTop = main.scrollHeight;
    };
    const { page, go } = open("connectors");
    await frames();
    page.main.scrollTop = 100;
    go("approvals");
    await frames();
    expect(page.scroll()).toBe(1316 - SEEN);
  });

  it("a page that scrolls itself a frame after it arrives rests where it put itself", async () => {
    world.heights = [1316];
    world.own = (main) => {
      nextFrame(() => {
        main.scrollTop = 300;
      });
    };
    const { page, go } = open("connectors");
    await frames();
    page.main.scrollTop = 957;
    go("approvals");
    await frames();
    expect(page.scroll()).toBe(300);
  });

  it("a page that keeps its place, moving inside itself (a receipt opened in What Atlas did, and back), keeps its scroll", async () => {
    const { page, go, goBack } = open("trail");
    await frames();
    page.main.scrollTop = 400;
    go("trail", "receipt-1");
    await frames();
    expect(page.scroll()).toBe(400);
    page.main.scrollTop = 450;
    goBack("key");
    await frames();
    expect(page.scroll()).toBe(450);
  });

  it("the page already open, opened again by its rail key, keeps its scroll (R7: as today)", async () => {
    const { page, go } = open("connectors");
    await frames();
    page.main.scrollTop = 600;
    go("connectors");
    await frames();
    expect(page.scroll()).toBe(600);
  });

  it("a page whose own scroll call runs after R1's is left alone by later effects", async () => {
    world.heights = [1316];
    const { page, go } = open("connectors");
    await frames();
    page.main.scrollTop = 957;
    go("approvals");
    await frames();
    page.main.scrollTop = 250;
    await frames();
    expect(page.scroll()).toBe(250);
  });
});
