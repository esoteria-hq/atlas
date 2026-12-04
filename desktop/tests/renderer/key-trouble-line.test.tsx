// P45 (built in the round 5 gate batch as R112): key trouble is said in the window, on the top
// bar's health line, in the words Settings › Voice and keys prints for it, with Fix opening that
// section. After Atlas out of reach and the model, before a lost connection. Not on Settings, whose
// Voice and keys says it in place. The capsule is not involved.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HEALTHY, keyNotices, keysCapsuleLine } from "../../src/shared/key-health";
import { FakeEngine } from "./fake-engine";
import { FakeKeys } from "./fake-keys";
import { openMainWindow, railTo } from "./open-main-window";

const line = () => screen.queryByRole("status", { name: "Atlas's health" });

describe("key trouble on the window's health line", () => {
  it("says the helper is missing on Home and Needs you, and Fix opens Settings › Voice and keys", async () => {
    const keys = new FakeKeys();
    keys.health = { ...HEALTHY, trouble: "helper_missing" };
    const { user } = await openMainWindow({ keys, platform: "darwin" });
    await waitFor(() => expect(line()).toHaveTextContent("Atlas can't hear fn on this Mac."));
    // Eight words or fewer on the line; the reason is its title and a screen reader's.
    expect(
      (line()?.querySelector("span")?.textContent ?? "").split(/\s+/).length,
    ).toBeLessThanOrEqual(8);
    await railTo(user, /^Needs you/);
    expect(line()).toHaveTextContent("Atlas can't hear fn on this Mac.");
    await user.click(within(line() as HTMLElement).getByRole("button", { name: "Fix" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
    expect(
      await screen.findByRole("region", { name: "Atlas can't hear fn on this Mac." }),
    ).toBeVisible();
    // On Settings the section says it in place: the line steps aside.
    expect(line()).toBeNull();
  });

  it("on Linux, which has no helper, says nothing of it: there is nothing to fix", async () => {
    const keys = new FakeKeys();
    keys.health = { ...HEALTHY, trouble: "helper_missing" };
    await openMainWindow({ keys, platform: "linux" });
    const main = () => document.querySelector("main") as HTMLElement;
    // The window has the keys' health once an invitation says Tap.
    await waitFor(() => expect(main()).toHaveTextContent(/Tap\s*Alt\s*Space/));
    expect(main().textContent).not.toMatch(/⌥/);
    expect(line()).toBeNull();
    for (const trouble of ["helper_missing", "helper_failed"] as const) {
      const health = { ...HEALTHY, trouble };
      const words = { dictate: "Right Ctrl", compose: "Alt+Space", platform: "linux" };
      expect(keyNotices(health, words)).toEqual([]);
      expect(keysCapsuleLine(health, words)).toBeNull();
    }
  });

  it("says a key another app holds, and nothing when the keys work", async () => {
    const keys = new FakeKeys();
    keys.health = { ...HEALTHY, taken: ["compose"] };
    await openMainWindow({ keys, platform: "darwin" });
    await waitFor(() => expect(line()).toHaveTextContent(/^Another app uses/));
    keys.tell(HEALTHY);
    await waitFor(() => expect(line()).toBeNull());
  });

  it("R119: while the keys are in trouble every invitation says Tap, never Hold; Hold once well", async () => {
    const keys = new FakeKeys();
    keys.health = { ...HEALTHY, trouble: "helper_missing" };
    await openMainWindow({ keys, platform: "darwin" });
    const main = () => document.querySelector("main") as HTMLElement;
    await waitFor(() => expect(main()).toHaveTextContent(/Tap\s*⌥/));
    expect(main().textContent).not.toMatch(/Hold\s*⌥/);
    keys.tell(HEALTHY);
    await waitFor(() => expect(main()).toHaveTextContent(/Hold\s*⌥/));
    expect(main().textContent).not.toMatch(/Tap\s*⌥/);
  });

  it("R119: in a chat while the keys are in trouble, the composer never offers Hold fn to dictate", async () => {
    const keys = new FakeKeys();
    keys.health = { ...HEALTHY, trouble: "helper_missing" };
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
    const { user } = await openMainWindow({ keys, platform: "darwin", engine });
    await user.click(await screen.findByRole("button", { name: "Acme" }));
    const box = await screen.findByRole("textbox", { name: "Message Atlas" });
    await user.click(box);
    const main = document.querySelector("main") as HTMLElement;
    await waitFor(() => expect(line()).toHaveTextContent("Atlas can't hear fn on this Mac."));
    expect(main.textContent).not.toMatch(/Hold/);
    expect(main.textContent).not.toMatch(/to dictate/);
  });
});
