// Settings › Auto-review › Files on your computer: opt-in whole-disk chat reach toggle.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, settingsTo } from "./open-main-window";

describe("Settings › Auto-review, whole-disk chat file reach", () => {
  it("stays hidden when unavailable (Mac or hosted server)", async () => {
    const engine = new FakeEngine();
    const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
    await settingsTo(page.user, "Auto-review");
    await screen.findByRole("region", { name: "Texts" });

    expect(screen.queryByRole("region", { name: /Files on your/ })).toBeNull();
  });

  it("shows and toggles whole-disk chat reach when available", async () => {
    const engine = new FakeEngine();
    engine.filesReach.state = { available: true, whole_disk: false, computer: "computer" };
    const page = await openMainWindow({ engine, sources: new FakeSettings().sources });
    await settingsTo(page.user, "Auto-review");

    const section = await screen.findByRole("region", { name: "Files on your computer" });
    const toggle = within(section).getByRole("switch", {
      name: "Reach files anywhere on disk in chat",
    });
    expect(toggle).toHaveAttribute("aria-checked", "false");

    await page.user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "true"));
    expect(engine.filesReach.state.whole_disk).toBe(true);

    await page.user.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "false"));
    expect(engine.filesReach.state.whole_disk).toBe(false);
  });
});
