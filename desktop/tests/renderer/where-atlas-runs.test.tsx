// Settings › Where Atlas runs
// (docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import type { AtlasPlace, Connected } from "../../src/shared/where-atlas-runs";
import { eventually } from "./eventually";
import { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow, settingsTo } from "./open-main-window";

const MAC_MINI: AtlasPlace = {
  on: "another-computer",
  address: "http://100.64.0.9:8700",
  computer: "Mac mini",
  thisComputerToo: true,
};

/** Main's side: the Atlas set up here, when there is one, is put back once; after that none is
 * set aside. */
function fakeWhere(place: AtlasPlace, connected: Connected = { ok: true }) {
  let setAside = place.on === "another-computer" && place.thisComputerToo;
  return {
    place: vi.fn(async () => place),
    connect: vi.fn(async (_code: string) => connected),
    switchToThisComputer: vi.fn(async (): Promise<"switched" | "none-here"> => {
      const was = setAside;
      setAside = false;
      return was ? "switched" : "none-here";
    }),
  } satisfies NonNullable<AtlasBridge["whereAtlasRuns"]>;
}

async function openWhere(place: AtlasPlace, connected?: Connected, platform = "darwin") {
  const where = fakeWhere(place, connected);
  const selfHosting = new FakeSelfHosting();
  const page = await openMainWindow({
    platform,
    bridge: { whereAtlasRuns: where, selfHosting: selfHosting.bridge },
  });
  const reopen = vi.fn(async () => undefined);
  window.atlas.signIn = { ...window.atlas.signIn, reopen };
  await settingsTo(page.user, "Where Atlas runs");
  await screen.findByRole("list", { name: "Atlas runs on" });
  return { ...page, where, reopen, selfHosting };
}

const section = (name: string) => screen.getByRole("region", { name });

describe("Settings › Where Atlas runs", () => {
  it("names this Mac and its address, and where the user's things live", async () => {
    await openWhere({ on: "this-computer", address: "http://127.0.0.1:8700" });

    const runsOn = screen.getByRole("list", { name: "Atlas runs on" });
    expect(runsOn).toHaveTextContent("This Mac");
    // An address on this computer is no help in words: it waits under the pointer.
    expect(runsOn).not.toHaveTextContent("http://127.0.0.1:8700");
    expect(within(runsOn).getByTitle("http://127.0.0.1:8700")).toBeInTheDocument();
    expect(runsOn).toHaveTextContent(
      "Your chats, what Atlas knows and your connections live there.",
    );
    expect(section("Connect to another computer")).toHaveTextContent(
      "On the other computer, on your network or Tailscale, run atlas connect and paste its code.",
    );
    expect(screen.queryByRole("button", { name: "Use this Mac" })).toBeNull();
  });

  it("on Atlas Cloud, offers no code box or cloud switch, since it is already connected there", async () => {
    await openWhere({ on: "esoteria", address: "https://atlas.esoteria.ai" });

    expect(screen.getByRole("list", { name: "Atlas runs on" })).toHaveTextContent("Atlas Cloud");
    expect(screen.queryByRole("region", { name: "Connect to another computer" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Atlas Cloud" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Paste the connect code" })).toBeNull();
  });

  it("on this computer, offers Sign in to Atlas Cloud and reopens after browser sign-in", async () => {
    const { user, reopen } = await openWhere({
      on: "this-computer",
      address: "http://127.0.0.1:8700",
    });
    const start = vi.fn(async () => "signed-in" as const);
    window.atlas.signIn = { ...window.atlas.signIn, start };

    const cloud = section("Atlas Cloud");
    await user.click(within(cloud).getByRole("button", { name: "Sign in to Atlas Cloud" }));

    expect(start).toHaveBeenCalledTimes(1);
    await eventually(() => expect(reopen).toHaveBeenCalledTimes(1));
  });
  it("connects by a pasted code, then opens Atlas again on it", async () => {
    const { user, where, reopen } = await openWhere({
      on: "this-computer",
      address: "http://127.0.0.1:8700",
    });

    await user.type(screen.getByLabelText("Paste the connect code"), "atlas1_abc");
    await user.click(screen.getByRole("button", { name: "Connect" }));

    expect(where.connect).toHaveBeenCalledWith("atlas1_abc");
    await eventually(() => expect(reopen).toHaveBeenCalledTimes(1));
  });

  it.each<[Connected, string]>([
    [
      { ok: false, why: "not-a-code", address: null },
      "That isn't a connect code. On the computer Atlas runs on, run atlas connect and paste the whole code it prints. Nothing changed.",
    ],
    [
      { ok: false, why: "unreachable", address: "http://100.64.0.9:8700" },
      "Atlas didn't answer at http://100.64.0.9:8700. Check that computer is on with Atlas running, and that this Mac can reach it on your network or Tailscale. Nothing changed.",
    ],
    [
      { ok: false, why: "refused", address: "http://100.64.0.9:8700" },
      "That Atlas didn't take this code. Run atlas connect there again and paste the new code. Nothing changed.",
    ],
  ])("says why a code changed nothing, and stays", async (connected, says) => {
    const { user, reopen } = await openWhere(
      { on: "this-computer", address: "http://127.0.0.1:8700" },
      connected,
    );

    await user.type(screen.getByLabelText("Paste the connect code"), "nope");
    await user.click(screen.getByRole("button", { name: "Connect" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(says);
    expect(reopen).not.toHaveBeenCalled();
  });

  it("names another computer as its Atlas does, and Use this Mac goes back to the Atlas here", async () => {
    const { user, where, reopen } = await openWhere(MAC_MINI);

    expect(screen.getByRole("list", { name: "Atlas runs on" })).toHaveTextContent("Mac mini");
    const instead = section("Run Atlas on this Mac instead");
    expect(instead).toHaveTextContent("Back to the Atlas on this Mac");
    await user.click(within(instead).getByRole("button", { name: "Use this Mac" }));

    expect(where.switchToThisComputer).toHaveBeenCalledTimes(1);
    await eventually(() => expect(reopen).toHaveBeenCalledTimes(1));
  });

  it("pressed again after Atlas failed to open again, Use this Mac only tries opening again", async () => {
    const { user, where, reopen, selfHosting } = await openWhere(MAC_MINI);
    reopen.mockRejectedValueOnce(new Error("relaunch failed"));
    const use = () =>
      user.click(
        within(section("Run Atlas on this Mac instead")).getByRole("button", {
          name: "Use this Mac",
        }),
      );

    await use();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Atlas couldn't open again by itself. Quit Atlas and open it again.",
    );
    await use();

    await eventually(() => expect(reopen).toHaveBeenCalledTimes(2));
    expect(where.switchToThisComputer).toHaveBeenCalledTimes(1);
    expect(selfHosting.runs).toBe(0);
    expect(screen.queryByRole("heading", { name: "Setting up Atlas on this Mac" })).toBeNull();
  });

  it("with no Atlas set up here, Use this Mac sets one up", async () => {
    const { user, reopen, selfHosting } = await openWhere({
      ...MAC_MINI,
      computer: null,
      thisComputerToo: false,
    });

    expect(screen.getByRole("list", { name: "Atlas runs on" })).toHaveTextContent(
      "Another computerhttp://100.64.0.9:8700 · not answering right now",
    );
    await user.click(screen.getByRole("button", { name: "Use this Mac" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Setting up Atlas on this Mac" }),
    ).toBeVisible();
    expect(selfHosting.runs).toBe(1);
    expect(reopen).not.toHaveBeenCalled();
  });
});

describe("Welcome's Connect to Atlas on another computer", () => {
  it("opens the code's box from Welcome and connects without setting this Mac up", async () => {
    const where = fakeWhere({ on: "nowhere" });
    const selfHosting = new FakeSelfHosting();
    const { user } = await openMainWindow({
      server: null,
      platform: "darwin",
      bridge: { whereAtlasRuns: where, selfHosting: selfHosting.bridge },
    });
    const reopen = vi.fn(async () => undefined);
    window.atlas.signIn = { ...window.atlas.signIn, reopen };
    await screen.findByRole("heading", { level: 1, name: "Welcome to Atlas" });

    await user.click(screen.getByRole("button", { name: "Connect to another computer" }));
    await screen.findByRole("heading", { level: 1, name: "Connect to Atlas on another computer" });
    await user.type(screen.getByLabelText("Paste the connect code"), "atlas1_abc");
    await user.click(screen.getByRole("button", { name: "Connect" }));

    await eventually(() => expect(reopen).toHaveBeenCalledTimes(1));
    expect(where.connect).toHaveBeenCalledWith("atlas1_abc");
    expect(selfHosting.runs).toBe(0);
  });

  it("fills the connect code from the Paste button", async () => {
    const where = fakeWhere({ on: "nowhere" });
    const { user } = await openMainWindow({
      server: null,
      platform: "darwin",
      bridge: { whereAtlasRuns: where, selfHosting: new FakeSelfHosting().bridge },
    });
    vi.spyOn(window.navigator.clipboard, "readText").mockResolvedValue("atlas1_clip\n");
    await screen.findByRole("heading", { level: 1, name: "Welcome to Atlas" });
    await user.click(screen.getByRole("button", { name: "Connect to another computer" }));

    await user.click(screen.getByRole("button", { name: "Paste connect code from clipboard" }));
    await eventually(() =>
      expect(screen.getByLabelText("Paste the connect code")).toHaveValue("atlas1_clip"),
    );
  });
});

describe("Settings › Where Atlas runs saved computers", () => {
  it("lists saved remote computers, switches to one, and removes another", async () => {
    const savedList = [
      { serverUrl: "http://100.64.0.9:8700", computer: "Mac mini", active: true },
      { serverUrl: "http://100.64.0.22:8700", computer: "Linux box", active: false },
    ];
    const switchTo = vi.fn(async () => ({ ok: true as const }));
    const removeSaved = vi.fn(async () => undefined);
    const where = {
      ...fakeWhere(MAC_MINI),
      saved: vi.fn(async () => savedList),
      switchTo,
      removeSaved,
    };
    const page = await openMainWindow({
      platform: "darwin",
      bridge: { whereAtlasRuns: where, selfHosting: new FakeSelfHosting().bridge },
    });
    const reopen = vi.fn(async () => undefined);
    window.atlas.signIn = { ...window.atlas.signIn, reopen };
    await settingsTo(page.user, "Where Atlas runs");

    const group = await screen.findByRole("region", { name: "Saved computers" });
    expect(group).toHaveTextContent("Mac mini");
    expect(group).toHaveTextContent("Linux box");
    expect(group).toHaveTextContent("Connected");

    await page.user.click(within(group).getByRole("button", { name: "Remove" }));
    expect(removeSaved).toHaveBeenCalledWith("http://100.64.0.22:8700");

    await page.user.click(within(group).getByRole("button", { name: "Switch" }));
    expect(switchTo).toHaveBeenCalledWith("http://100.64.0.22:8700");
    await eventually(() => expect(reopen).toHaveBeenCalledTimes(1));
  });

  it("saves and clears self-hosted real-time webhooks behind Advanced, and hides them on Esoteria's server", async () => {
    const { user, engine } = await openWhere({
      on: "this-computer",
      address: "http://127.0.0.1:8700",
    });

    const webhooks = await screen.findByRole("region", { name: "Real-time webhooks" });
    await user.click(
      within(screen.getByRole("region", { name: "Advanced" })).getByText("Advanced"),
    );
    await user.selectOptions(within(webhooks).getByLabelText("Webhook delivery mode"), "relay");
    await user.type(
      within(webhooks).getByLabelText("Relay address"),
      "wss://relay.example.com/ws/relay",
    );
    await user.type(within(webhooks).getByLabelText("Relay token"), "tok-secret-1");
    await user.click(within(webhooks).getByRole("button", { name: "Save webhooks" }));

    await waitFor(() =>
      expect(within(webhooks).getByRole("button", { name: "Clear token" })).toBeVisible(),
    );
    expect(engine.bringing.changes).toEqual([
      {
        method: "bringing.set_webhooks",
        params: {
          mode: "relay",
          public_url: null,
          relay_url: "wss://relay.example.com/ws/relay",
          relay_token: "tok-secret-1",
          clear_relay_token: false,
        },
      },
    ]);
    expect(
      within(webhooks).getByText("Restart Atlas for webhook routing changes to take effect."),
    ).toBeVisible();

    await user.click(within(webhooks).getByRole("button", { name: "Clear token" }));
    await waitFor(() =>
      expect(within(webhooks).queryByRole("button", { name: "Clear token" })).toBeNull(),
    );
  });

  it("hides real-time webhooks on Esoteria's server", async () => {
    await openWhere({ on: "esoteria", address: "https://atlas.esoteria.ai" });
    expect(screen.queryByRole("region", { name: "Real-time webhooks" })).toBeNull();
  });
});
