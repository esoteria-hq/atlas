// T7 (A-HELD-5 ruling 6): coming back to a page whose row that was left has not drawn yet, with
// nothing touched. Rule C.6 says focus goes back to the row that was left. Another row now sitting
// at its old place must not take it meanwhile and end the watch, or the row left never gets focus
// back once it draws.
import { useStore } from "@nanostores/react";
import { act, render, screen } from "@testing-library/react";
import { atom, type WritableAtom } from "nanostores";
import { useRef } from "react";
import { afterEach, expect, it } from "vitest";
import { useKeepPlace } from "../../src/renderer/app/shell/keep-place";
import { back, navigate, navInit, type NavState } from "../../src/renderer/app/shell/nav-stack";

/** Home: the row left (keyed, drawn once its read lands) above a row that is always drawn. */
function Window({ $nav, $drawn }: { $nav: WritableAtom<NavState>; $drawn: WritableAtom<boolean> }) {
  const main = useRef<HTMLElement>(null);
  useKeepPlace(main, $nav);
  const { section } = useStore($nav);
  const drawn = useStore($drawn);
  return (
    <>
      <nav aria-label="Atlas">
        <button type="button">Calendar</button>
      </nav>
      <main ref={main} tabIndex={-1}>
        {section === "home" && (
          <>
            {drawn && (
              <div data-list-key="starter:qbr">
                <button type="button" data-roving="">
                  Draft the QBR
                </button>
              </div>
            )}
            <div data-list-key="person:acme">
              <button type="button" data-roving="">
                Call Acme
              </button>
            </div>
          </>
        )}
      </main>
    </>
  );
}

afterEach(() => {
  delete document.documentElement.dataset.keyboard;
});

const frame = () => act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));
const key = (name: string) => screen.getByRole("button", { name });

it("coming back with nothing touched, the row that was left takes focus once it draws, not the row at its old place", async () => {
  const $nav = atom<NavState>(navInit("home"));
  const $drawn = atom(true);
  render(<Window $nav={$nav} $drawn={$drawn} />);
  act(() => key("Draft the QBR").focus());
  act(() => key("Calendar").focus());
  act(() => $nav.set(navigate($nav.get(), "calendar")));
  await frame();
  // Home comes back before its first row's read lands: Call Acme now sits where it was.
  // Led by the keyboard, so the row itself takes focus back (10.8: in a window the pointer led, a
  // come-back with no key gives the row as its list's stop instead).
  document.documentElement.dataset.keyboard = "";
  act(() => $drawn.set(false));
  act(() => $nav.set(back($nav.get(), "home")));
  await frame();
  await frame();
  act(() => $drawn.set(true));
  await frame();
  expect(document.activeElement).toBe(key("Draft the QBR"));
});
