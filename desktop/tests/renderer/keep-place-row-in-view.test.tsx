// A lit row is never off the pane (A-KEYS-16 ruling 1, the verifier's F2): when the row left takes
// focus itself on a come-back (made with a key, or in a window already led by the keyboard), the
// scroll place is given back and then the row is brought into view by the app's own least move
// (`bringIntoView`: 12 px clear of the pane's foot, never under a pinned label); where the two
// differ, the row in view wins. A come-back with no key in a window the pointer led lights nothing,
// and its scroll place comes back as it was.
import { useStore } from "@nanostores/react";
import { act, render, screen } from "@testing-library/react";
import { atom, type WritableAtom } from "nanostores";
import { useRef } from "react";
import { afterEach, expect, it } from "vitest";
import { comeBackByKey, useKeepPlace } from "../../src/renderer/app/shell/keep-place";
import { back, navigate, navInit, type NavState } from "../../src/renderer/app/shell/nav-stack";
import { ROVING_ROW, useRovingList } from "../../src/renderer/components/use-roving-list";
import { ROW_CLEAR_PX, UNDER_LABEL_PX } from "../../src/renderer/lib/scroll-into-view";

/** The pane at 840x560: main shows 552 px. A pinned label 30 px tall heads the rows' section. */
const SEEN = 552;
const LABEL = 30;
const ROW = 40;
/** Where each row sits in main's content, px from its top. */
const AT: Record<string, number> = {
  "Cash for the next 13 weeks": 40,
  "Payments matched to invoices": 565,
};

function Rows() {
  const rows = useRovingList<HTMLUListElement>();
  return (
    <section>
      <h2 data-section-label="" style={{ position: "sticky", top: "0px" }}>
        Payments
      </h2>
      <ul aria-label="Payments" ref={rows.ref} onKeyDown={rows.onKeyDown} onFocus={rows.onFocus}>
        {Object.keys(AT).map((name) => (
          <li key={name}>
            <button type="button" {...ROVING_ROW}>
              {name}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Window({ $nav }: { $nav: WritableAtom<NavState> }) {
  const main = useRef<HTMLElement>(null);
  useKeepPlace(main, $nav);
  const { section } = useStore($nav);
  return (
    <>
      <nav aria-label="Atlas">
        <button type="button">Calendar</button>
      </nav>
      <main ref={main} tabIndex={-1}>
        {section === "home" && <Rows />}
      </main>
    </>
  );
}

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
const key = (name: string) => screen.getByRole("button", { name });
const root = document.documentElement;
const box = (top: number, height: number) =>
  ({ top, bottom: top + height, height, left: 0, right: 800, width: 800, x: 0, y: top }) as DOMRect;

/** Lays the page out: main's scroll place is kept, and each row and the label stand where the
 * scroll place puts them. */
function layOut() {
  const main = screen.getByRole("main");
  let scroll = 0;
  Object.defineProperty(main, "scrollTop", {
    configurable: true,
    get: () => scroll,
    set: (top: number) => {
      scroll = top;
    },
  });
  main.getBoundingClientRect = () => box(0, SEEN);
  return {
    main,
    scroll: () => scroll,
    place: () => {
      for (const [name, at] of Object.entries(AT))
        if (screen.queryByRole("button", { name }))
          key(name).getBoundingClientRect = () => box(at - scroll, ROW);
      const label = document.querySelector<HTMLElement>("[data-section-label]");
      if (label) label.getBoundingClientRect = () => box(0, LABEL);
    },
  };
}

afterEach(() => {
  delete root.dataset.keyboard;
});

/** Home left on `name` at scroll place `left`, Calendar, then back: by a key, or with none in a
 * window led by the keyboard or by the pointer. */
async function comeBack(name: string, left: number, how: "key" | "keyboard-led" | "pointer-led") {
  const $nav = atom<NavState>(navInit("home"));
  render(<Window $nav={$nav} />);
  const page = layOut();
  page.place();
  act(() => key(name).focus());
  page.main.scrollTop = left;
  act(() => key("Calendar").focus());
  act(() => $nav.set(navigate($nav.get(), "calendar")));
  await frame();
  page.main.scrollTop = 0;
  if (how === "keyboard-led") root.dataset.keyboard = "";
  const goBack = () => {
    $nav.set(back($nav.get(), "home"));
  };
  act(() => (how === "key" ? comeBackByKey(goBack) : goBack()));
  page.place();
  await frame();
  await frame();
  return page;
}

/** The row's box against the pane: whole, 12 px clear of the foot and clear of the pinned label. */
function inView(name: string, scroll: number) {
  const top = (AT[name] ?? Number.NaN) - scroll;
  return top >= LABEL + UNDER_LABEL_PX - 0.5 && top + ROW + ROW_CLEAR_PX <= SEEN + 0.5;
}

it.each(["key", "keyboard-led"] as const)(
  "the row left below the pane at its old scroll place (%s): it takes focus and is brought into view",
  async (how) => {
    // Left at scroll 0, the row 13 px below the pane's foot (the verifier's F2 at 840x560).
    const page = await comeBack("Payments matched to invoices", 0, how);
    expect(document.activeElement).toBe(key("Payments matched to invoices"));
    expect(page.scroll()).toBe(565 + ROW + ROW_CLEAR_PX - SEEN);
    expect(inView("Payments matched to invoices", page.scroll())).toBe(true);
  },
);

it.each(["key", "keyboard-led"] as const)(
  "the row left under the pinned label at its old scroll place (%s): it is brought out from under it",
  async (how) => {
    const page = await comeBack("Cash for the next 13 weeks", 30, how);
    expect(document.activeElement).toBe(key("Cash for the next 13 weeks"));
    expect(page.scroll()).toBe(40 - LABEL - UNDER_LABEL_PX);
    expect(inView("Cash for the next 13 weeks", page.scroll())).toBe(true);
  },
);

it("a row left in view keeps its old scroll place exactly", async () => {
  const page = await comeBack("Payments matched to invoices", 200, "key");
  expect(page.scroll()).toBe(200);
});

it("a come-back with no key in a window the pointer led: the old scroll place only, nothing lit", async () => {
  const page = await comeBack("Payments matched to invoices", 0, "pointer-led");
  expect(document.activeElement).toBe(screen.getByRole("list", { name: "Payments" }));
  expect(page.scroll()).toBe(0);
});
