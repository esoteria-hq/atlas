// A Forget leaves none of the forgotten words in the page copy on this computer.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { memoryShelf } from "./memory-shelf";
import { NO_MEMORY_FILES } from "./fake-memory-engine";
import { openMainWindow, railTo, searchTo, statuses } from "./open-main-window";

const LINE = "Lives in Pune.";

function engineThatKnows(): FakeEngine {
  const engine = new FakeEngine();
  engine.whatAtlasKnows.overview = {
    points: [
      {
        id: "about:1",
        text: LINE,
        shown: LINE,
        group: "you",
        kind: "about",
        source: null,
        at: null,
        raw: null,
      },
    ],
    unavailable: [],
  };
  engine.whatAtlasKnows.files = {
    ...NO_MEMORY_FILES,
    about: {
      lines: [{ text: LINE, shown: LINE, source: null, at: null }],
      used: 20,
      cap: 4000,
    },
  };
  return engine;
}

const kept = (shelf: ReturnType<typeof memoryShelf>) => JSON.stringify([...shelf.reads.values()]);
/** The page copy writes a read a second after it lands: on the fake clock, not a real second. */
const written = () => act(() => vi.advanceTimersByTimeAsync(1_000));
/** The user, each click moving the fake clock on rather than waiting for its next real step. */
const onTheClock = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

describe("a Forget and the page copy", () => {
  beforeEach(() => {
    vi.stubGlobal("indexedDB", undefined);
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  // The clock goes back to real in dom-setup's clean-up, after the one fake frame that stops
  // jsdom's frame timer: switched here first, that timer would stay on the fake clock, and later
  // tests in this window would get no animation frame.
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("Forget everywhere leaves the line's words in no page read kept on this computer", async () => {
    const shelf = memoryShelf();
    const engine = engineThatKnows();
    await openMainWindow({ engine, pageCopy: shelf });
    const user = onTheClock();
    await searchTo(user, "What Atlas knows");
    await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
    await user.click(screen.getByRole("button", { name: "Everything Atlas knows" }));
    const about = await screen.findByRole("article", { name: "About you" });
    await written();
    await waitFor(() => expect(kept(shelf)).toContain(LINE));

    await user.click(within(about).getByRole("button", { name: `Forget: ${LINE}` }));
    await user.click(within(about).getByRole("button", { name: "Forget everywhere" }));
    await waitFor(() =>
      expect(statuses().some((said) => said.startsWith("Forgotten everywhere"))).toBe(true),
    );

    await written();
    expect(kept(shelf)).not.toContain(LINE);
  });

  it("Forget everything leaves what Atlas knew in no page read kept on this computer", async () => {
    const shelf = memoryShelf();
    const engine = engineThatKnows();
    await openMainWindow({ engine, pageCopy: shelf });
    const user = onTheClock();
    await searchTo(user, "What Atlas knows");
    await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
    await written();
    await waitFor(() => expect(kept(shelf)).toContain(LINE));

    await railTo(user, "Settings");
    const tabs = screen.getByRole("navigation", { name: "Settings" });
    await user.click(within(tabs).getByRole("button", { name: "Privacy" }));
    await user.click(await screen.findByRole("button", { name: "Forget everything" }));
    const drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));
    await waitFor(() =>
      expect(statuses().some((said) => said.startsWith("Forgotten:"))).toBe(true),
    );

    await written();
    expect(kept(shelf)).not.toContain(LINE);
  });
});
