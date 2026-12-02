// A Forget leaves none of the forgotten words in the page copy on this computer: once the engine
// has forgotten (a line's Forget everywhere, or Privacy's Forget everything), the window empties
// its copy and keeps copying, so a page read before the Forget isn't kept, open or not.
import { cleanup, screen, waitFor, within } from "@testing-library/react";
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

/** Every read the copy holds, as the next window would find it. */
const kept = (shelf: ReturnType<typeof memoryShelf>) => JSON.stringify([...shelf.reads.values()]);

describe("a Forget and the page copy", () => {
  beforeEach(() => vi.stubGlobal("indexedDB", undefined));
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("Forget everywhere leaves the line's words in no page read kept on this computer", async () => {
    const shelf = memoryShelf();
    const engine = engineThatKnows();
    const { user } = await openMainWindow({ engine, pageCopy: shelf });
    await searchTo(user, "What Atlas knows");
    await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
    await user.click(screen.getByRole("button", { name: "Everything Atlas knows" }));
    const about = await screen.findByRole("article", { name: "About you" });
    await waitFor(() => expect(kept(shelf)).toContain(LINE), { timeout: 3000 });

    await user.click(within(about).getByRole("button", { name: `Forget: ${LINE}` }));
    await user.click(within(about).getByRole("button", { name: "Forget everywhere" }));
    await waitFor(() =>
      expect(statuses().some((said) => said.startsWith("Forgotten everywhere"))).toBe(true),
    );

    await waitFor(() => expect(kept(shelf)).not.toContain(LINE), { timeout: 3000 });
  });

  it("Forget everything leaves what Atlas knew in no page read kept on this computer", async () => {
    const shelf = memoryShelf();
    const engine = engineThatKnows();
    const { user } = await openMainWindow({ engine, pageCopy: shelf });
    await searchTo(user, "What Atlas knows");
    await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
    await waitFor(() => expect(kept(shelf)).toContain(LINE), { timeout: 3000 });

    await railTo(user, "Settings");
    const tabs = screen.getByRole("navigation", { name: "Settings" });
    await user.click(within(tabs).getByRole("button", { name: "Privacy" }));
    await user.click(await screen.findByRole("button", { name: "Forget everything" }));
    const drawer = screen.getByRole("dialog", { name: "Forget everything?" });
    await user.click(within(drawer).getByRole("button", { name: "Forget everything" }));
    await waitFor(() =>
      expect(statuses().some((said) => said.startsWith("Forgotten:"))).toBe(true),
    );

    await waitFor(() => expect(kept(shelf)).not.toContain(LINE), { timeout: 3000 });
  });
});
