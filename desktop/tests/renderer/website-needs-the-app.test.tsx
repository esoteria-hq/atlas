// The website says what needs the Atlas app where it would be, and nothing it offers can only fail:
// a Mac file is read from the Mac that has it through the engine (mac_file.read) and downloads,
// never opens in Finder; Settings has no keys or updates; Connectors and meetings point at the app.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

const NOTES = "~/Documents/Acme call notes.md";

/** The rep's Account at a server that has published the Mac app. */
const PUBLISHED = new FakeAccount({
  email: "priya@acme.com",
  signed_in_with: "google",
  devices: [],
  shared_key: false,
  mac_app: "/download",
});

async function atTheWebsite(answer: string) {
  const engine = new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "Find my Acme notes"],
      ["atlas", answer],
    ],
    "Acme",
  );
  const page = await openMainWindow({
    engine,
    platform: "web",
    bridge: { account: PUBLISHED.bridge },
  });
  return { ...page, engine };
}

describe("a Mac file at the website", () => {
  it("is read from the rep's Mac through Atlas, previews, and downloads", async () => {
    const { user, engine } = await atTheWebsite(`Here they are.\n\nMEDIA:${NOTES}`);
    engine.macFiles[NOTES] = new TextEncoder().encode("# Acme\n\nPriya wants a pilot.");
    const saved = vi.fn<(name: string, bytes: Uint8Array) => Promise<string | null>>(
      async (name) => name,
    );
    window.atlas.files.saveToDownloads = saved;
    await openFromRail("Acme");

    const card = await waitFor(() => {
      const current = within(sessionLog()).getByRole("group", { name: "Acme call notes.md" });
      expect(current).toHaveTextContent("~/Documents");
      return current;
    });
    expect(within(card).queryByRole("button", { name: "Show in Finder" })).toBeNull();
    expect(within(card).queryByRole("button", { name: "Open" })).toBeNull();

    await user.click(within(card).getByRole("button", { name: "Open preview" }));
    const pane = await screen.findByRole("complementary", { name: "Preview" });
    expect(await within(pane).findByText("Priya wants a pilot.")).toBeInTheDocument();

    await user.click(within(card).getByRole("button", { name: "Download" }));
    await waitFor(() => expect(saved).toHaveBeenCalledTimes(1));
    expect(saved.mock.calls[0]?.[0]).toBe("Acme call notes.md");
  });

  it("says so when the rep's Mac can't be reached", async () => {
    await atTheWebsite(`Here they are.\n\nMEDIA:${NOTES}`);
    await openFromRail("Acme");

    await waitFor(() => {
      const card = within(sessionLog()).getByRole("group", { name: "Acme call notes.md" });
      expect(card).toHaveTextContent("Your Mac isn't reachable right now");
    });
  });
});

describe("what the website leaves to the app", () => {
  it("Settings has no keys or updates", async () => {
    const { user } = await atTheWebsite("Hi.");
    await railTo(user, "Settings");

    const tabs = within(screen.getByRole("navigation", { name: "Settings" }));
    expect(tabs.queryByRole("button", { name: "Voice and keys" })).toBeNull();
    expect(tabs.queryByRole("button", { name: "Updates" })).toBeNull();
    // The app's order, less what the website leaves to the app.
    expect(tabs.getAllByRole("button").map((tab) => tab.textContent)).toEqual([
      "Account",
      "Auto-review",
      "What Atlas brings you",
      "Billing",
      "Invite",
      "Model",
      "Vault",
      "Privacy",
    ]);
  });

  it("Connectors says the Mac's apps connect in the Atlas app", async () => {
    const { user } = await atTheWebsite("Hi.");
    await railTo(user, "Connectors");

    expect(
      await screen.findByText(/iMessage, Apple Notes, your Mac's files and Obsidian connect/),
    ).toBeInTheDocument();
    expect((await screen.findAllByRole("link", { name: "Get the Mac app" }))[0]).toHaveAttribute(
      "href",
      "/download",
    );
  });
});
