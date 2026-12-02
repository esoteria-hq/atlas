// The browsers and computers signed in to the rep's Account, as the gateway lists them
// (window.atlas.account), each matched to the computer it is on the device line: signed out one
// one by one, each sign-out also forgetting that computer in the engine; never all at once.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AccountView } from "../../src/contract/generated";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";

const NOW = Date.now() / 1000;

function priya() {
  const engine = new FakeEngine();
  engine.rep = {
    name: "Priya Raman",
    mailbox: { provider: "google", address: "priya@acme.com" },
    addresses: ["priya@acme.com"],
    devices: [
      {
        id: "this-mac",
        name: "Studio",
        platform: "macos",
        last_seen: NOW,
        signed_in_as: "dev_studio",
      },
      {
        id: "win-1",
        name: "ThinkPad",
        platform: "windows",
        last_seen: NOW - 7200,
        signed_in_as: "dev_thinkpad",
      },
      {
        id: "old-mac",
        name: "Old iMac",
        platform: "macos",
        last_seen: NOW - 86_400,
        signed_in_as: null,
      },
    ],
    timezone: null,
  };
  return engine;
}

function signedIn(): AccountView {
  const device = (id: string, kind: "website" | "desktop", label: string, here = false) => ({
    id,
    kind,
    label,
    signed_in_at: NOW - 86_400,
    last_seen: NOW - 60,
    here,
  });
  return {
    email: "priya@acme.com",
    signed_in_with: "google",
    devices: [
      device("dev_studio", "desktop", "Set up by an admin", true),
      device("dev_chrome", "website", "Chrome on a Mac"),
      device("dev_thinkpad", "desktop", "Priya's ThinkPad"),
    ],
    shared_key: false,
    mac_app: null,
  };
}

async function openAccount(engine: FakeEngine, account: FakeAccount) {
  const opened = await openMainWindow({ engine, bridge: { account: account.bridge } });
  await railTo(opened.user, "Settings");
  await opened.user.click(
    within(screen.getByRole("navigation", { name: "Settings" })).getByRole("button", {
      name: "Account",
    }),
  );
  await screen.findByRole("article", { name: "Studio" });
  return opened;
}

describe("Devices signed in to the Account", () => {
  it("lists each sign-in under the computer it is, a browser as a browser", async () => {
    await openAccount(priya(), new FakeAccount(signedIn()));

    expect(screen.getByRole("article", { name: "Studio" })).toHaveTextContent("This device");
    expect(screen.getByRole("article", { name: "Chrome on a Mac" })).toHaveTextContent("Browser");
    expect(screen.getByRole("article", { name: "ThinkPad" })).toHaveTextContent("Windows PC");
    // A computer still on the key it was set up with is listed, with no sign-out of its own.
    const old = screen.getByRole("article", { name: "Old iMac" });
    expect(within(old).queryByRole("button", { name: /Sign out/ })).toBeNull();
    expect(
      within(screen.getByRole("article", { name: "Studio" })).queryByRole("button", {
        name: /Sign out/,
      }),
    ).toBeNull();
  });

  it("signs a browser out after the rep says yes", async () => {
    const account = new FakeAccount(signedIn());
    const engine = priya();
    const { user } = await openAccount(engine, account);

    const chrome = screen.getByRole("article", { name: "Chrome on a Mac" });
    await user.click(within(chrome).getByRole("button", { name: "Sign out Chrome on a Mac" }));
    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    await waitFor(() => expect(account.signedOut).toEqual(["dev_chrome"]));
    await waitFor(() =>
      expect(screen.queryByRole("article", { name: "Chrome on a Mac" })).toBeNull(),
    );
    expect(statuses()).toContain("Chrome on a Mac is signed out.");
    expect(engine.rep.devices.map((d) => d.id)).toEqual(["this-mac", "win-1", "old-mac"]);
  });

  it("signing a computer out forgets it in the engine too", async () => {
    const account = new FakeAccount(signedIn());
    const engine = priya();
    const { user } = await openAccount(engine, account);

    const thinkpad = screen.getByRole("article", { name: "ThinkPad" });
    await user.click(within(thinkpad).getByRole("button", { name: "Sign out ThinkPad" }));
    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    await waitFor(() => expect(account.signedOut).toEqual(["dev_thinkpad"]));
    await waitFor(() =>
      expect(engine.rep.devices.map((d) => d.id)).toEqual(["this-mac", "old-mac"]),
    );
  });

  it("says nothing changed when the gateway refuses", async () => {
    const account = new FakeAccount(signedIn());
    account.refusing = true;
    const { user } = await openAccount(priya(), account);

    const chrome = screen.getByRole("article", { name: "Chrome on a Mac" });
    await user.click(within(chrome).getByRole("button", { name: "Sign out Chrome on a Mac" }));
    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    await waitFor(() =>
      expect(statuses()).toContain("Atlas couldn't sign Chrome on a Mac out. Nothing changed."),
    );
    expect(screen.getByRole("article", { name: "Chrome on a Mac" })).toBeInTheDocument();
  });

  it("without a gateway to ask, lists the computers as the engine knows them", async () => {
    await openAccount(priya(), new FakeAccount(null));

    expect(screen.getByRole("article", { name: "ThinkPad" })).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: "Chrome on a Mac" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Sign out everywhere else" })).toBeNull();
  });
});
