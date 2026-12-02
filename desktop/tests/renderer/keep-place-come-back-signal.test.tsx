// One come-back signal (A-KEYS-7 ruling 7(c), note one): `$comingBackTo` says a page is being come
// back to for every place it was left on, a row with no list key included (then it holds ""), and
// says nothing once the row has focus back.
import { useStore } from "@nanostores/react";
import { act, render, screen } from "@testing-library/react";
import { atom, type WritableAtom } from "nanostores";
import { useRef } from "react";
import { afterEach, expect, it } from "vitest";
import { $comingBackTo, comingBack, useKeepPlace } from "../../src/renderer/app/shell/keep-place";
import { back, navigate, navInit, type NavState } from "../../src/renderer/app/shell/nav-stack";

/** Home with one row that has no list key, drawn once `$drawn` says its read has landed. */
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
        {section === "home" && drawn && (
          <button type="button" data-roving="">
            Draft the QBR
          </button>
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

it("coming back to a row with no list key says so until the row has focus back", async () => {
  const $nav = atom<NavState>(navInit("home"));
  const $drawn = atom(true);
  render(<Window $nav={$nav} $drawn={$drawn} />);
  act(() => key("Draft the QBR").focus());
  act(() => key("Calendar").focus());
  act(() => $nav.set(navigate($nav.get(), "calendar")));
  await frame();
  expect($comingBackTo.get()).toBeNull();
  // Led by the keyboard, so the row itself takes focus back (10.8: in a window the pointer led, a
  // come-back with no key gives the row as its list's stop instead).
  document.documentElement.dataset.keyboard = "";
  act(() => $drawn.set(false));
  act(() => $nav.set(back($nav.get(), "home")));
  await frame();
  expect($comingBackTo.get()).toBe("");
  act(() => $drawn.set(true));
  await frame();
  expect(document.activeElement).toBe(key("Draft the QBR"));
  expect($comingBackTo.get()).toBeNull();
});

/** Settings with one section row, drawn on Settings alone. */
function SettingsWindow({ $nav }: { $nav: WritableAtom<NavState> }) {
  const main = useRef<HTMLElement>(null);
  useKeepPlace(main, $nav);
  const { section } = useStore($nav);
  return (
    <main ref={main} tabIndex={-1}>
      {section === "settings" && (
        <button type="button" data-roving="">
          Privacy
        </button>
      )}
    </main>
  );
}

it("a come-back up a crumb that stays on its page is over with that move: a later window opening the page is no come-back", async () => {
  // Escape up Settings' crumb from a section a level down stays on Settings, so no page change
  // took the come-back it noted; the next window's rail arrival on Settings did, and the row left
  // there before became the section list's stop (CI run 44955288705: ArrowDown went to Privacy).
  const $nav = atom<NavState>(navInit("settings"));
  const first = render(<SettingsWindow $nav={$nav} />);
  act(() => key("Privacy").focus());
  act(() => $nav.set(navigate($nav.get(), "home")));
  act(() => $nav.set(navigate($nav.get(), "settings", { tab: "privacy" })));
  act(() =>
    comingBack({ section: "settings", id: null }, () => $nav.set(navigate($nav.get(), "settings"))),
  );
  await frame();
  first.unmount();

  const $next = atom<NavState>(navInit("home"));
  render(<SettingsWindow $nav={$next} />);
  act(() => $next.set(navigate($next.get(), "settings")));
  expect($comingBackTo.get()).toBeNull();
});
