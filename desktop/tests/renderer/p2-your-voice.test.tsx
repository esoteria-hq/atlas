// P2-C2: Adding a writing rule and refreshing Your voice on demand from the Memory page.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { NO_MEMORY_FILES } from "./fake-memory-engine";
import { openMainWindow, searchTo } from "./open-main-window";

it("adds a writing rule and triggers Refresh voice from Your voice", async () => {
  const engine = new FakeEngine();
  engine.whatAtlasKnows.overview = {
    points: [
      {
        id: "about:1",
        text: "Dana covers the Nordics.",
        shown: "Dana covers the Nordics.",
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
    voice: {
      lines: ["Writes warm, short emails."],
      learned: [],
      said: [],
      read_from: 14,
      read_on: "2026-10-08",
      learned_at: 1_791_500_000,
    },
  };
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "What Atlas knows");
  await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
  const details = screen.queryByRole("button", { name: "Everything Atlas knows" });
  if (details) await user.click(details);
  const nav = await screen.findByRole("navigation", { name: "What Atlas knows, by section" });
  await user.click(within(nav).getByRole("button", { name: /Your voice/ }));

  const input = await screen.findByRole("textbox", { name: "Add a writing rule" });
  await user.type(input, "Never use exclamation marks.");
  await user.click(screen.getByRole("button", { name: "Add" }));

  await waitFor(() =>
    expect(engine.requests).toContainEqual(
      expect.objectContaining({
        method: "memory.add_line",
        params: { file: "voice", text: "Never use exclamation marks." },
      }),
    ),
  );

  await user.click(screen.getByRole("button", { name: "Refresh voice" }));
  await waitFor(() =>
    expect(engine.requests).toContainEqual(
      expect.objectContaining({ method: "memory.refresh_voice", params: {} }),
    ),
  );
  expect((await screen.findAllByText(/Refreshing your voice/)).length).toBeGreaterThan(0);
});
