// Note five (A-KEYS-8 ruling 2; DESIGN-ROUND-START-TILES 10.6 line 2): code puts focus on a thing
// that acts only when the window shows it. A come-back in a window the keyboard did not lead gives
// back the scroll place and the tile he left as its list's tab stop, with focus on that list and
// never on the tile; Tab or ArrowDown then lands on the tile he left, Home on the first. Led by the
// keyboard: the tile itself. A row he left with no list of its own: the scroll place, focus on main.
// This is the come-back with no key (a swipe, a crumb or Back pressed by pointer, 10.8 (a)); the
// come-back made with a key is come-back-by-key.test.tsx. Note six's walking keys on the list are
// roving-list-walking-keys.test.tsx.
import { useStore } from "@nanostores/react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { atom, type WritableAtom } from "nanostores";
import { useRef } from "react";
import { afterEach, expect, it } from "vitest";
import { useKeepPlace } from "../../src/renderer/app/shell/keep-place";
import { back, navigate, navInit, type NavState } from "../../src/renderer/app/shell/nav-stack";
import { ROVING_ROW, useRovingList } from "../../src/renderer/components/use-roving-list";
import { ringsFollowTab } from "../../src/renderer/lib/keyboard-focus";

const STARTS = ["People to sell to", "A first email", "A note to someone you know"];

function Starts() {
  const rows = useRovingList<HTMLUListElement>();
  return (
    <ul
      aria-label="What Atlas does here"
      ref={rows.ref}
      onKeyDown={rows.onKeyDown}
      onFocus={rows.onFocus}
    >
      {STARTS.map((name) => (
        <li key={name}>
          <button type="button" {...ROVING_ROW}>
            {name}
          </button>
        </li>
      ))}
    </ul>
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
        {section === "home" && (
          <>
            <Starts />
            <button type="button" data-roving="">
              A row with no list
            </button>
          </>
        )}
      </main>
    </>
  );
}

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
const key = (name: string) => screen.getByRole("button", { name });
const list = () => screen.getByRole("list", { name: "What Atlas does here" });

let stopRings: () => void = () => undefined;
afterEach(() => stopRings());

/** Home, left on `name`, gone to Calendar and come back by Back. `keyboard`: the window was led by
 * the keyboard when he came back. */
async function comeBack(name: string, keyboard: boolean) {
  stopRings = ringsFollowTab();
  const $nav = atom<NavState>(navInit("home"));
  render(<Window $nav={$nav} />);
  act(() => key(name).focus());
  act(() => key("Calendar").focus());
  act(() => $nav.set(navigate($nav.get(), "calendar")));
  await frame();
  if (keyboard) fireEvent.keyDown(key("Calendar"), { key: "Tab" });
  else fireEvent.pointerDown(document.body);
  act(() => $nav.set(back($nav.get(), "home")));
  await frame();
  await frame();
}

it("pointer-led: focus is on the list, the tile left is its tab stop, and Tab lands on it", async () => {
  await comeBack("A note to someone you know", false);
  expect(document.activeElement).toBe(list());
  expect(key("A note to someone you know")).toHaveAttribute("tabindex", "0");
  expect(key("People to sell to")).toHaveAttribute("tabindex", "-1");
  await userEvent.tab();
  expect(document.activeElement).toBe(key("A note to someone you know"));
});

it("keyboard-led: the tile left itself has focus", async () => {
  await comeBack("A note to someone you know", true);
  expect(document.activeElement).toBe(key("A note to someone you know"));
});

it("pointer-led, a row with no list of its own: focus on main, never the row", async () => {
  await comeBack("A row with no list", false);
  expect(document.activeElement).toBe(screen.getByRole("main"));
});
