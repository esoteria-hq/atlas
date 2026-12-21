// A self-hosted Atlas.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import type { AtlasBridge, ServerConnection } from "../../src/preload/bridge";
import { sectionOf } from "../../src/renderer/app/settings/SettingsPage";
import type { AtlasPlace } from "../../src/shared/where-atlas-runs";
import { $signingOut } from "../../src/renderer/store/sign-out";
import { FakeSettings } from "./fake-settings";
import { FakeEngine } from "./fake-engine";
import { FakeSelfHosting } from "./fake-self-hosting";
import { DEV_SERVER, openMainWindow, railTo, signIn, statuses } from "./open-main-window";

const OWN_ENGINE: ServerConnection = { ...DEV_SERVER, selfHosted: true };
const STUDIO: ServerConnection = {
  serverUrl: "http://100.101.102.103:8700",
  token: "studio-key",
  selfHosted: true,
};
const ON_STUDIO: AtlasPlace = {
  on: "another-computer",
  address: STUDIO.serverUrl,
  computer: "Studio",
  thisComputerToo: true,
};
const whereAtlasRuns = (place: AtlasPlace) => ({
  place: async () => place,
  connect: async () => ({ ok: true }) as const,
  switchToThisComputer: async () => "switched" as const,
});

/** Opens the window signed out of `server`, with `bridge`'s parts of main. */
async function openSignedOut(server: ServerConnection, bridge: Partial<AtlasBridge>) {
  vi.useFakeTimers();
  onTestFinished(() => {
    signIn.verdict = "signed-in";
    vi.useRealTimers();
  });
  const engine = new FakeEngine();
  engine.refusing = true;
  signIn.verdict = "signed-out";
  await openMainWindow({ engine, server, bridge });
  const reopen = vi.fn(async () => undefined);
  window.atlas.signIn = { ...window.atlas.signIn, reopen };
  await act(() => vi.advanceTimersByTimeAsync(2_000));
  return { reopen };
}

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const sections = () =>
  within(screen.getByRole("navigation", { name: "Settings" }))
    .getAllByRole("button")
    .map((key) => key.textContent);

async function openSettings(
  server: ServerConnection = OWN_ENGINE,
  bridge: Partial<AtlasBridge> = {},
) {
  const fake = new FakeSettings();
  const page = await openMainWindow({ server, sources: fake.sources, bridge });
  await railTo(page.user, "Settings");
  await screen.findByRole("heading", { level: 1, name: "Settings" });
  return page;
}

function engineWithGoogle(address = "priya@acme.com") {
  const engine = new FakeEngine();
  engine.rep = { ...engine.rep, name: "Priya Raman", mailbox: { provider: "google", address } }; // allow-word: rep
  const google = engine.connect(address);
  return { engine, google };
}

describe("a self-hosted Atlas", () => {
  it("leaves Billing, Invite and Tell us out of Settings", async () => {
    await openSettings();
    await screen.findByRole("region", { name: "Account" });
    expect(sections()).not.toContain("Billing");
    expect(sections()).not.toContain("Invite");
    expect(sections()).not.toContain("Tell us");
    expect(sections()).toContain("Models");
  });

  it("offers no Tell us in the rail", async () => {
    await openMainWindow({ server: OWN_ENGINE });
    await within(rail()).findByRole("button", { name: "Home" });
    expect(within(rail()).queryByRole("button", { name: "Tell us" })).not.toBeInTheDocument();
  });

  it("offers Sign out of Atlas, saying who is cut off, what this Mac deletes and how to come back", async () => {
    const here = new FakeSelfHosting();
    here.signsInHere = true;
    const { user } = await openSettings(OWN_ENGINE, { selfHosting: here.bridge });
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });

    expect(
      await within(sure).findByText(
        "Every window signed in with this key stops working at once: this one, and any on other computers connected to this Atlas.",
      ),
    ).toBeVisible();
    expect(
      within(sure).getByText(
        "On this Mac, Atlas also deletes what it kept for you here: drafts, Glances not yet sent, saved copies of pages, and its log. A meeting still recording stops and is saved to your Atlas first, with any recording waiting to be sent; one that can't be sent is deleted. Your chats, what Atlas knows and your connections stay in your Atlas.",
      ),
    ).toBeVisible();
    expect(within(sure).getByText("To come back, press Sign in on this Mac.")).toBeVisible();
  });

  it("for an Atlas on this Mac the installer didn't set up, the way back is atlas setup", async () => {
    const { user } = await openSettings();
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });

    expect(
      await within(sure).findByText("To come back, run atlas setup on this Mac."),
    ).toBeVisible();
  });

  it("for an Atlas on another computer, Sign out names it, leaves this Mac's own Atlas out, and the way back is a connect code", async () => {
    const { user } = await openSettings(STUDIO, { whereAtlasRuns: whereAtlasRuns(ON_STUDIO) });
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });

    expect(
      await within(sure).findByText(
        "Every window signed in with this key stops working at once: this one, Studio's own, and any on other computers connected to the Atlas on Studio.",
      ),
    ).toBeVisible();
    expect(
      within(sure).getByText("To come back, run atlas connect on Studio and paste its code here."),
    ).toBeVisible();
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

  it("signed out of the Atlas set up here, signs back in on this Mac with no Terminal", async () => {
    const here = new FakeSelfHosting();
    here.signsInHere = true;
    const { reopen } = await openSignedOut(OWN_ENGINE, { selfHosting: here.bridge });

    expect(screen.getByRole("heading", { name: "This computer is signed out." })).toBeVisible();
    expect(
      screen.getByText(
        "Your Atlas on this Mac doesn't take this app's key any more, so Atlas has stopped here. Nothing leaves meanwhile, and everything stays: your chats, what Atlas knows and your connections.",
      ),
    ).toBeVisible();
    expect(screen.queryByText(/atlas setup/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Sign in on this Mac" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(here.signedInHere).toBe(1);
    expect(reopen).toHaveBeenCalledTimes(1);
  });

  it("holds Sign in on this Mac while a Sign out pressed here is still forgetting", async () => {
    const here = new FakeSelfHosting();
    here.signsInHere = true;
    $signingOut.set(true);
    onTestFinished(() => $signingOut.set(false));
    await openSignedOut(OWN_ENGINE, { selfHosting: here.bridge });

    expect(screen.getByRole("button", { name: "Sign in on this Mac" })).toBeDisabled();
  });

  it("when this Mac can't make a key, points to atlas setup", async () => {
    const here = new FakeSelfHosting();
    here.signsInHere = true;
    here.signInHereEnds = "failed";
    const { reopen } = await openSignedOut(OWN_ENGINE, { selfHosting: here.bridge });

    fireEvent.click(screen.getByRole("button", { name: "Sign in on this Mac" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(statuses()).toContain(
      "Atlas couldn't sign this Mac in here. Run atlas setup on this Mac, then Check again.",
    );
    expect(reopen).not.toHaveBeenCalled();
  });

  it("says so when this Mac's Atlas doesn't answer the sign-in, and opens nothing", async () => {
    const here = new FakeSelfHosting();
    here.signsInHere = true;
    here.signInHereEnds = "unreachable";
    const { reopen } = await openSignedOut(OWN_ENGINE, { selfHosting: here.bridge });

    fireEvent.click(screen.getByRole("button", { name: "Sign in on this Mac" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(statuses()).toContain("Atlas on this Mac hasn't answered yet. Try again in a moment.");
    expect(reopen).not.toHaveBeenCalled();
  });

  it("signed out of the Atlas on another computer, takes a connect code from it", async () => {
    await openSignedOut(STUDIO, {
      selfHosting: new FakeSelfHosting().bridge,
      whereAtlasRuns: whereAtlasRuns(ON_STUDIO),
    });

    expect(
      screen.getByText(
        "The Atlas on Studio doesn't take this Mac's key any more, so Atlas has stopped here. On Studio, run atlas connect and paste its code below. Nothing leaves meanwhile, and everything stays: your chats, what Atlas knows and your connections.",
      ),
    ).toBeVisible();
    expect(screen.getByLabelText("Paste the connect code")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Sign in on this Mac" })).not.toBeInTheDocument();
  });

  it("back in through atlas setup and Check again, with no restart, Settings still offers Sign out", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine, server: DEV_SERVER });
    signIn.verdict = "signed-out";
    engine.refusing = true;
    await act(async () => engine.drop());
    await screen.findByRole("heading", { name: "This computer is signed out." });

    window.atlas.connection = async () => OWN_ENGINE;
    signIn.verdict = "signed-in";
    engine.refusing = false;
    await user.click(screen.getByRole("button", { name: "Check again" }));
    await railTo(user, "Settings");

    expect(await screen.findByRole("button", { name: "Sign out of Atlas" })).toBeVisible();
  });

  it("keeps all of them on Esoteria's server", async () => {
    await openSettings(DEV_SERVER);
    await screen.findByRole("button", { name: "Sign out of Atlas" });
    expect(sections()).toEqual(expect.arrayContaining(["Billing", "Invite", "Tell us"]));
    expect(within(rail()).queryByRole("button", { name: "Tell us" })).not.toBeInTheDocument();
  });

  it("shows local Atlas identity separately from connected email and links to Connectors", async () => {
    const { engine } = engineWithGoogle();
    const { user } = await openMainWindow({ engine, server: OWN_ENGINE });
    await railTo(user, "Settings");
    await screen.findByRole("heading", { level: 2, name: "Account" });

    const you = screen.getByRole("region", { name: "You" });
    await waitFor(() => expect(you).toHaveTextContent("Local Atlas on this Mac"));
    expect(you).toHaveTextContent("Connected email");
    expect(you).toHaveTextContent("priya@acme.com");
    expect(you).toHaveTextContent("Google");
    expect(screen.getByText(/To sign out of Google, use/)).toBeVisible();

    await user.click(within(you).getByRole("button", { name: "Manage in Connectors" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Connectors" })).toBeVisible();
  });

  it("leaves Google connected on local Sign out unless the user checks the disconnect box", async () => {
    onTestFinished(() => $signingOut.set(false));
    const { engine } = engineWithGoogle();
    const signOut = vi.fn(async () => undefined);
    const { user } = await openMainWindow({
      engine,
      server: OWN_ENGINE,
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut,
          forget: async () => [],
          reopen: async () => undefined,
        },
      },
    });
    await railTo(user, "Settings");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });

    const box = within(sure).getByRole("checkbox", {
      name: /Also disconnect Google \(priya@acme\.com\)/,
    });
    expect(box).not.toBeChecked();
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(signOut).toHaveBeenCalledTimes(1));
    expect(engine.requests.filter((r) => r.method === "connection.remove")).toHaveLength(0);
  });

  it("disconnects Google before signing out when the user checks Also disconnect Google", async () => {
    onTestFinished(() => $signingOut.set(false));
    const { engine, google } = engineWithGoogle();
    const order: string[] = [];
    const baseRemove = engine.handlers["connection.remove"];
    engine.handlers["connection.remove"] = (params, exchange) => {
      order.push(`disconnect:${String((params as { connection_id?: string }).connection_id)}`);
      baseRemove(params, exchange);
    };
    const signOut = vi.fn(async () => {
      order.push("sign-out");
    });
    const { user } = await openMainWindow({
      engine,
      server: OWN_ENGINE,
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut,
          forget: async () => [],
          reopen: async () => undefined,
        },
      },
    });
    await railTo(user, "Settings");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });

    const box = within(sure).getByRole("checkbox", {
      name: /Also disconnect Google \(priya@acme\.com\)/,
    });
    await user.click(box);
    expect(box).toBeChecked();
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(signOut).toHaveBeenCalledTimes(1));
    expect(order).toEqual([`disconnect:${google.id}`, "sign-out"]);
  });

  it("aborts local Sign out when disconnecting Google fails", async () => {
    const { engine } = engineWithGoogle();
    engine.handlers["connection.remove"] = (_params, { refuse }) => {
      refuse({ code: -32603, message: "Could not revoke." });
    };
    const signOut = vi.fn(async () => undefined);
    const { user } = await openMainWindow({
      engine,
      server: OWN_ENGINE,
      bridge: {
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut,
          forget: async () => [],
          reopen: async () => undefined,
        },
      },
    });
    await railTo(user, "Settings");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await user.click(
      within(sure).getByRole("checkbox", { name: /Also disconnect Google \(priya@acme\.com\)/ }),
    );
    await user.click(within(sure).getByRole("button", { name: "Sign out" }));

    await waitFor(() =>
      expect(statuses()).toContain("Atlas could not disconnect Google. Nothing changed."),
    );
    expect(signOut).not.toHaveBeenCalled();
  });

  it("signed out of the Atlas set up here, offers Sign in to Atlas Cloud and Connect to another computer", async () => {
    const here = new FakeSelfHosting();
    here.signsInHere = true;
    await openSignedOut(OWN_ENGINE, { selfHosting: here.bridge });

    fireEvent.click(screen.getByRole("button", { name: "Sign in to Atlas Cloud" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByRole("heading", { level: 1, name: "Sign in to Atlas Cloud" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Continue with Google" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Continue with Microsoft" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(
      screen.getByRole("heading", { level: 1, name: "This computer is signed out." }),
    ).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Connect to it" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(
      screen.getByRole("heading", { level: 1, name: "Connect to Atlas on another computer" }),
    ).toBeVisible();
  });

  it("disconnecting Google in Connectors clarifies that Atlas stays signed in", async () => {
    const { engine } = engineWithGoogle();
    const { user } = await openMainWindow({ engine, server: OWN_ENGINE });
    await railTo(user, "Connectors");
    await user.click(await screen.findByRole("button", { name: "Manage Google" }));
    await user.click(await screen.findByRole("button", { name: "Disconnect" }));
    const confirm = await screen.findByRole("dialog", { name: "Disconnect Google?" });
    expect(
      within(confirm).getByText("Atlas stays signed in with your chats and other apps."),
    ).toBeVisible();
  });

  it("manages local profiles inside Settings Account without adding anything to the main sidebar", async () => {
    const profiles: {
      id: string;
      name: string;
      active: boolean;
      isDefault: boolean;
      port: number | null;
    }[] = [{ id: "default", name: "Default", active: true, isDefault: true, port: null }];
    let activeId = "default";
    const switched: string[] = [];
    const reopen = vi.fn(async () => undefined);
    const localProfilesBridge: NonNullable<AtlasBridge["localProfiles"]> = {
      list: async () => ({
        supported: true,
        activeId,
        profiles: profiles.map((p) => ({ ...p, active: p.id === activeId })),
      }),
      create: async (name) => {
        const next = {
          id: name.toLowerCase(),
          name,
          active: false,
          isDefault: false,
          port: 8701,
        };
        profiles.push(next);
        return { ok: true, profile: next };
      },
      rename: async (id, name) => {
        const found = profiles.find((p) => p.id === id);
        if (!found) return { ok: false, reason: "Not found" };
        found.name = name;
        return { ok: true, profile: { ...found } };
      },
      switchTo: async (id) => {
        activeId = id;
        switched.push(id);
        const found = profiles.find((p) => p.id === id);
        if (!found) return { ok: false, reason: "Not found" };
        return { ok: true, profile: { ...found, active: true } };
      },
    };
    const { user } = await openMainWindow({
      engine: new FakeEngine(),
      server: OWN_ENGINE,
      bridge: {
        localProfiles: localProfilesBridge,
        signIn: {
          check: async () => "signed-in",
          start: async () => "cancelled",
          cancel: async () => undefined,
          signOut: async () => undefined,
          forget: async () => [],
          reopen,
        },
      },
    });
    expect(within(rail()).queryByRole("button", { name: /Profiles/i })).not.toBeInTheDocument();

    await railTo(user, "Settings");
    const section = await screen.findByRole("region", { name: "Profiles on this Mac" });
    expect(within(section).getByText("Default")).toBeVisible();

    await user.click(within(section).getByRole("button", { name: "New profile" }));
    await user.type(within(section).getByRole("textbox", { name: "Profile name" }), "Personal");
    await user.click(within(section).getByRole("button", { name: "Create" }));

    await waitFor(() => expect(within(section).getByText("Personal")).toBeVisible());
    await user.click(within(section).getByRole("button", { name: "Switch to Personal" }));

    await waitFor(() => expect(reopen).toHaveBeenCalledTimes(1));
    expect(switched).toEqual(["personal"]);
  });
});
