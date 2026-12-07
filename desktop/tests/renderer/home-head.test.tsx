// The orb sits on the greeting's line, 48 px, or 36 under 600 px of window height.
import { screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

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
