// The composer's Dictate tip names the key that dictates on this computer: fn on a Mac, Right Ctrl
// on Windows, and on Linux, which has no helper, the backup chord main holds there, tapped
// (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md).
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HEALTHY, type KeysHealth } from "../../src/shared/key-health";
import type { Chord } from "../../src/shared/keys";
import { FakeEngine } from "./fake-engine";
import { FakeKeys } from "./fake-keys";
import { openMainWindow } from "./open-main-window";

/** A chat's composer on `platform` with the keys' `health`, the user in its field. */
async function composerOn(platform: string, health: KeysHealth): Promise<HTMLElement> {
  const keys = new FakeKeys();
  keys.health = health;
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
  const { user } = await openMainWindow({ keys, platform, engine });
  await user.click(await screen.findByRole("button", { name: "Acme" }));
  await user.click(await screen.findByRole("textbox", { name: "Message Atlas" }));
  return document.querySelector("main") as HTMLElement;
}

const ALT_SHIFT_SPACE: Chord = { code: "Space", keycode: 49, modifiers: ["option", "shift"] };
const NO_HELPER: KeysHealth = { ...HEALTHY, trouble: "helper_missing", backup: ALT_SHIFT_SPACE };

describe("the composer's Dictate tip", () => {
  it("on a Mac, Hold fn to dictate", async () => {
    await composerOn("darwin", HEALTHY);
    const tip = await screen.findByTitle("Hold fn to dictate");
    expect(within(tip).getByText("fn")).toBeVisible();
  });

  it("on Windows, Hold Right Ctrl to dictate", async () => {
    await composerOn("win32", HEALTHY);
    const tip = await screen.findByTitle("Hold Right Ctrl to dictate");
    expect(within(tip).getByText("Right Ctrl")).toBeVisible();
  });

  it("on Linux, which has no helper, Tap Alt+Shift+Space to dictate: the backup that works there", async () => {
    const main = await composerOn("linux", NO_HELPER);
    const tip = await screen.findByTitle("Tap Alt+Shift+Space to dictate");
    for (const cap of ["Alt", "Shift", "Space"]) expect(within(tip).getByText(cap)).toBeVisible();
    expect(main.textContent).not.toMatch(/Right Ctrl|fn to dictate|Hold/);
  });

  it("on Linux, where no key is held, a chord the user chose is tapped too", async () => {
    const keys = new FakeKeys();
    keys.choices = { ...keys.choices, dictate: { ...ALT_SHIFT_SPACE, code: "KeyD", keycode: 2 } };
    keys.health = NO_HELPER;
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openMainWindow({ keys, platform: "linux", engine });
    await user.click(await screen.findByRole("button", { name: "Acme" }));
    await user.click(await screen.findByRole("textbox", { name: "Message Atlas" }));
    expect(await screen.findByTitle("Tap Alt+Shift+D to dictate")).toBeVisible();
  });

  it("on Linux, Talk to Atlas is tapped even before main says how the keys are", async () => {
    const main = await composerOn("linux", HEALTHY);
    await screen.findByTitle("Tap Alt+Space and say it");
    expect(main.textContent).not.toMatch(/Hold/);
  });

  it("on Linux, before main holds the backup, names no key to dictate", async () => {
    const main = await composerOn("linux", { ...NO_HELPER, backup: null });
    await screen.findByTitle("Tap Alt+Space and say it");
    expect(main.textContent).not.toMatch(/to dictate|Right Ctrl/);
  });
});
