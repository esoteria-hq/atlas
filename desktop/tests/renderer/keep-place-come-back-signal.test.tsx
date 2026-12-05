// One come-back signal: `$comingBackTo` says a page is being come back to for every place it was
// left on.
import { useStore } from "@nanostores/react";
import { act, render, screen } from "@testing-library/react";
import { atom, type WritableAtom } from "nanostores";
import { useRef } from "react";
import { afterEach, expect, it } from "vitest";
import { $comingBackTo, comingBack, useKeepPlace } from "../../src/renderer/app/shell/keep-place";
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
