// Coming back to a page whose row that was left has not drawn yet, with nothing touched.
import { useStore } from "@nanostores/react";
import { act, render, screen } from "@testing-library/react";
import { atom, type WritableAtom } from "nanostores";
import { useRef } from "react";
import { afterEach, expect, it } from "vitest";
import { useKeepPlace } from "../../src/renderer/app/shell/keep-place";
import { back, navigate, navInit, type NavState } from "../../src/renderer/app/shell/nav-stack";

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
  document.documentElement.dataset.keyboard = "";
  act(() => $drawn.set(false));
  act(() => $nav.set(back($nav.get(), "home")));
  await frame();
  await frame();
  act(() => $drawn.set(true));
  await frame();
  expect(document.activeElement).toBe(key("Draft the QBR"));
});
