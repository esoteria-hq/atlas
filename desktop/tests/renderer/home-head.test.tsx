// Builder C, A-R19 (audit/FIX-SPEC-AREAS.md): the orb sits on the greeting's line, 48 px, or 36
// under 600 px of window height, the pair centred; above the greeting only on first run, at 72.
import { screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { holdUp } from "./home-today-world";

function windowOf(height: number) {
  vi.stubGlobal("matchMedia", (query: string) => {
    const max = /max-height: (\d+)px/.exec(query);
    return {
      matches: max ? height <= Number(max[1]) : false,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    };
  });
}
afterEach(() => vi.unstubAllGlobals());

const orbOf = (main: HTMLElement) => main.querySelector<HTMLCanvasElement>("section canvas");

it("the orb and the greeting share one centred row, the orb 48 px", async () => {
  windowOf(800);
  await openMainWindow();
  const heading = await screen.findByRole("heading", { level: 1 });
  const row = heading.parentElement;
  expect(row).toHaveAttribute("data-home-head");
  expect(row).toHaveClass("flex", "items-center", "justify-center", "gap-3.5");
  const orb = row?.querySelector("canvas");
  expect(orb?.style.width).toBe("48px");
  expect(orb?.style.height).toBe("48px");
  // The orb is to the greeting's left.
  expect(row?.firstElementChild).toBe(orb);
});

it("keeps the same row when a stop arrives, so the head never jumps", async () => {
  windowOf(800);
  const engine = new FakeEngine();
  holdUp(engine);
  await openMainWindow({ engine });
  await screen.findByRole("region", { name: "Stopping Atlas" });
  const heading = screen.getByRole("heading", { level: 1 });
  expect(heading.parentElement?.querySelector("canvas")?.style.width).toBe("48px");
});

it("under 600 px of window height the orb is 36 px, still on the greeting's line", async () => {
  windowOf(560);
  await openMainWindow();
  const heading = await screen.findByRole("heading", { level: 1 });
  const orb = heading.parentElement?.querySelector("canvas");
  expect(orb?.style.width).toBe("36px");
});

it("on first run the orb is 72 px above the greeting, not on its line", async () => {
  windowOf(800);
  const engine = new FakeEngine();
  engine.discovery = {
    state: "waiting",
    started_at: null,
    window_after: null,
    first_card_at: null,
    target_at: null,
    findings: [],
    accounts: [],
  };
  await openMainWindow({ engine });
  await screen.findByText("Connect your email and Atlas starts looking.");
  const main = screen.getByRole("main");
  await waitFor(() => expect(main.querySelector("[data-first-run]")).not.toBeNull());
  const orb = orbOf(main);
  expect(orb?.style.width).toBe("72px");
  const heading = screen.getByRole("heading", { level: 1 });
  expect(heading.parentElement?.querySelector("canvas")).toBeNull();
  expect((orb?.compareDocumentPosition(heading) ?? 0) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(
    0,
  );
});
