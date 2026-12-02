// A self-hosted Atlas: the window's server is the user's own engine (client.json's `self_hosted`,
// written by `atlas setup`), with no Esoteria gateway in front. What only the gateway backs is
// left out: Billing and Invite in Settings, Tell us in the rail, and Sign out of Atlas, which would
// leave the user at a sign-in their own engine doesn't have. Signed out, it asks for `atlas setup`
// again rather than Esoteria's sign-in. The same window on Esoteria's server keeps them all.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import type { ServerConnection } from "../../src/preload/bridge";
import { sectionOf } from "../../src/renderer/app/settings/SettingsPage";
import { FakeSettings } from "./fake-settings";
import { FakeEngine } from "./fake-engine";
import { DEV_SERVER, openMainWindow, railTo, signIn, statuses } from "./open-main-window";

const OWN_ENGINE: ServerConnection = { ...DEV_SERVER, selfHosted: true };

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const sections = () =>
  within(screen.getByRole("navigation", { name: "Settings" }))
    .getAllByRole("button")
    .map((key) => key.textContent);

async function openSettings(server: ServerConnection = OWN_ENGINE) {
  const fake = new FakeSettings();
  const page = await openMainWindow({ server, sources: fake.sources });
  await railTo(page.user, "Settings");
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  return page;
}

describe("a self-hosted Atlas", () => {
  it("leaves Billing and Invite out of Settings", async () => {
    await openSettings();
    await screen.findByRole("region", { name: "Account" });
    expect(sections()).not.toContain("Billing");
    expect(sections()).not.toContain("Invite");
    expect(sections()).toContain("Model");
  });

  it("offers no Tell us in the rail", async () => {
    await openMainWindow({ server: OWN_ENGINE });
    await within(rail()).findByRole("button", { name: "Home" });
    expect(within(rail()).queryByRole("button", { name: "Tell us" })).not.toBeInTheDocument();
  });

  it("offers no Sign out of Atlas", async () => {
    await openSettings();
    await screen.findByRole("region", { name: "Devices" });
    expect(screen.queryByRole("button", { name: "Sign out of Atlas" })).not.toBeInTheDocument();
  });

  it("opens a link to Billing on its first section", async () => {
    await openMainWindow({ server: OWN_ENGINE });
    expect(sectionOf("billing", true)).toBe("account");
    expect(sectionOf("invite", true)).toBe("account");
    expect(sectionOf("billing", false)).toBe("billing");
  });

  it("signed out, asks for atlas setup again instead of Esoteria's sign-in", async () => {
    vi.useFakeTimers();
    onTestFinished(() => {
      signIn.verdict = "signed-in";
      vi.useRealTimers();
    });
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "signed-out";
    await openMainWindow({ engine, server: OWN_ENGINE });
    await act(() => vi.advanceTimersByTimeAsync(1_000));

    expect(screen.getByRole("heading", { name: "This computer is signed out." })).toBeVisible();
    expect(screen.getByText(/Run atlas setup where Atlas runs, then Check again\./)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Sign in" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(statuses()).toContain("Still signed out. Run atlas setup, then Check again.");

    signIn.verdict = "signed-in";
    engine.refusing = false;
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(rail()).toBeInTheDocument();
  });

  it("keeps all of them on Esoteria's server", async () => {
    await openSettings(DEV_SERVER);
    await screen.findByRole("button", { name: "Sign out of Atlas" });
    expect(sections()).toEqual(expect.arrayContaining(["Billing", "Invite"]));
    expect(within(rail()).getByRole("button", { name: "Tell us" })).toBeInTheDocument();
  });
});
