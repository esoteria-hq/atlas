// The website.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RpcRequest } from "../../src/contract/generated";
import { createEngineClient } from "../../src/renderer/api";
import { eventually } from "./eventually";
import { NEEDS_THE_APP, webBridge } from "../../web/bridge";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { FakeSocket } from "./fake-socket";
import { openMainWindow, railTo } from "./open-main-window";

afterEach(() => vi.unstubAllGlobals());

describe("the web bridge", () => {
  it("dials the website's own address with no key", async () => {
    expect(await webBridge().connection()).toEqual({ serverUrl: location.origin, token: "" });
  });

  it("frames a Canvas from the engine's sealed page at this site, and prints none", async () => {
    const bridge = webBridge();

    expect(await bridge.canvases.serve({ fileId: "canvas-v1", module: "", theme: "dark" })).toBe(
      "/canvases/canvas-v1?theme=dark",
    );
    expect(bridge.canvases.savePdf).toBeUndefined();
  });

  it("says what needs the Atlas app instead of failing quietly", async () => {
    const bridge = webBridge();

    await expect(bridge.obsidian.read()).rejects.toThrow(NEEDS_THE_APP);
    await expect(bridge.mac.switchOn("imessage")).rejects.toThrow(NEEDS_THE_APP);
    await expect(bridge.meetings.start(null)).rejects.toThrow(NEEDS_THE_APP);
    expect(await bridge.keys.choose(bridge.keys.now())).toBe(NEEDS_THE_APP);
    expect(await bridge.mac.read()).toEqual([]);
    expect(await bridge.mac.file("~/Work/deck.pptx")).toBeNull();
    expect((await bridge.updates.state()).checks).toBe(false);
    expect(bridge.platform).toBe("web");
  });

  it("reads the Account and signs Devices out at its own address, with its cookie", async () => {
    const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () =>
      Response.json({ signed_out: 1 }),
    );
    vi.stubGlobal("fetch", fetch);

    expect(await webBridge().account.signOut("dev_0123456789abcdef")).toBe(1);
    expect(fetch).toHaveBeenCalledWith("/account/devices/dev_0123456789abcdef/sign-out", {
      method: "POST",
      credentials: "same-origin",
    });
  });

  it("an answer it can't read fails the sign-out, so the window says nothing changed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<html>Bad gateway</html>", { status: 200 })),
    );

    await expect(webBridge().account.signOut("dev_0123456789abcdef")).rejects.toThrow();
  });

  it("leases its notifications under this browser's own Device at the gateway", async () => {
    const view = {
      email: "priya@acme.com",
      signed_in_with: "google",
      shared_key: false,
      mac_app: null,
      devices: [
        {
          id: "dev_mac",
          kind: "desktop",
          label: "Mac",
          signed_in_at: 1,
          last_seen: 2,
          here: false,
        },
        {
          id: "dev_here",
          kind: "website",
          label: "Chrome",
          signed_in_at: 1,
          last_seen: 2,
          here: true,
        },
      ],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json(view)),
    );

    expect(await webBridge().alerts.deviceId()).toBe("dev_here");
  });

  it("checks its sign-in at the website's own health check", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 401 })),
    );
    expect(await webBridge().signIn.check()).toBe("signed-out");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 200 })),
    );
    expect(await webBridge().signIn.check()).toBe("signed-in");
  });

  it("keeps draft text in this browser", () => {
    const drafts = webBridge().drafts;
    drafts.setText("chat:1", "Draft a note to Acme");

    expect(webBridge().drafts.read().drafts["chat:1"]?.text).toBe("Draft a note to Acme");
    drafts.setText("chat:1", "");
    expect(webBridge().drafts.read().drafts["chat:1"]).toBeUndefined();
  });

  it("lets go of draft text an older page or a broken copy kept", () => {
    for (const kept of ["{not json", "null", '["Hi"]', '"Hi"']) {
      localStorage.setItem("atlas.drafts", kept);
      expect(webBridge().drafts.read()).toEqual({ drafts: {}, error: null });
    }
    localStorage.setItem("atlas.drafts", JSON.stringify({ "chat:1": 7, "chat:2": "Hi Acme" }));
    expect(webBridge().drafts.read().drafts).toEqual({ "chat:2": { text: "Hi Acme", files: [] } });
  });
});

describe("the website's connection to Atlas", () => {
  function websiteClient() {
    const server = {
      refusing: true,
      sockets: [] as FakeSocket[],
      receive: (socket: FakeSocket, request: RpcRequest) =>
        socket.deliver({ jsonrpc: "2.0", id: request.id, result: {} }),
      forget: () => undefined,
    };
    vi.stubGlobal(
      "WebSocket",
      class extends FakeSocket {
        constructor(url: string, protocols?: string | string[]) {
          super(url, protocols, server);
          server.sockets.push(this);
        }
      },
    );
    window.atlas = webBridge();
    return { engine: createEngineClient(), server };
  }

  let before: typeof window.atlas;
  beforeEach(() => {
    before = window.atlas;
    vi.useFakeTimers();
  });
  afterEach(() => {
    window.atlas = before;
    vi.useRealTimers();
  });

  it("holds a request made before it opens, and sends it once it does", async () => {
    const { engine, server } = websiteClient();
    engine.start();
    const asked = engine.request("ping", {});
    await vi.advanceTimersByTimeAsync(2_000);
    expect(server.sockets.length).toBeGreaterThan(1);

    server.refusing = false;
    await vi.advanceTimersByTimeAsync(4_000);

    await expect(asked).resolves.toEqual({});
    expect(server.sockets.at(-1)?.url).toBe(`${location.origin.replace(/^http/, "ws")}/ws`);
    engine.close();
  });

  it("holds a press made before it opens, Tell us's note, and sends it once, when it does", async () => {
    const { engine, server } = websiteClient();
    const sent: RpcRequest[] = [];
    const answer = server.receive;
    server.receive = (socket, request) => {
      sent.push(request);
      answer(socket, request);
    };
    engine.start();
    const note = engine.once("feedback.send", { words: "Love the briefs" });
    await vi.advanceTimersByTimeAsync(2_000);

    server.refusing = false;
    await vi.advanceTimersByTimeAsync(4_000);

    await expect(note).resolves.toEqual({});
    expect(sent.filter(({ method }) => method === "feedback.send")).toHaveLength(1);
    engine.close();
  });

  it("refuses it once it hasn't opened in 10 s", async () => {
    const { engine } = websiteClient();
    engine.start();
    const asked = expect(engine.request("ping", {})).rejects.toMatchObject({
      code: null,
      message: "Atlas can't be reached.",
    });
    await vi.advanceTimersByTimeAsync(10_000);

    await asked;
    engine.close();
  });
});

describe("the Compose key at the website", () => {
  it("is Talk to Atlas's chord, held, wherever a hint names it", async () => {
    await openMainWindow({ platform: "web" });

    const box = (await screen.findByRole("textbox", { name: "Ask Atlas" })).closest("form");
    const door = box?.nextElementSibling as HTMLElement;
    await waitFor(() => expect(door).toHaveTextContent(/^Hold\s*Ctrl\s*Shift\s*Space\s*and say/));
  });
});

describe("onboarding at the website", () => {
  it("offers Connect your mail and calendar on Atlas Cloud Web, and Skip for now opens Atlas", async () => {
    const computer = new FakeComputer({ onboarded: false });
    const { user, openSignIn } = await openMainWindow({ computer, platform: "web" });

    expect(
      await screen.findByRole("heading", { level: 1, name: "Connect your mail and calendar" }),
    ).toBeVisible();
    expect(
      screen.getByText("Signing in goes straight to Google or Microsoft and back to Atlas Cloud."),
    ).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Skip for now" }));
    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
    expect(computer.onboarded).toBe(true);
    expect(openSignIn).not.toHaveBeenCalled();
  });

  it("shows Choose your AI before mail on Web when the engine needs a model key", async () => {
    const computer = new FakeComputer({ onboarded: false });
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    await openMainWindow({ computer, engine, platform: "web" });

    expect(await screen.findByRole("heading", { level: 1, name: "Choose your AI" })).toBeVisible();
  });

  it("opens Atlas directly when no mail provider is offered, and retries when finish fails", async () => {
    const computer = new FakeComputer({ onboarded: false });
    computer.finishRefused = true;
    const engine = new FakeEngine();
    engine.providers = [];
    const { user } = await openMainWindow({ computer, engine, platform: "web" });

    expect(await screen.findByRole("alert")).toHaveTextContent("Atlas's server answered badly");
    computer.finishRefused = false;
    await user.click(screen.getByRole("button", { name: "Open Atlas" }));
    expect(await screen.findByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
  });
});

describe("signing out at the website", () => {
  it("explains that only this browser leaves and the user can sign in again", async () => {
    const { user } = await openMainWindow({ platform: "web" });
    await railTo(user, "Settings");
    await user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const dialog = screen.getByRole("dialog", { name: "Sign out of Atlas?" });
    expect(
      within(dialog).getByText(
        "This browser will be signed out. You can sign in again with your work account. Your other devices stay signed in, and your data stays.",
      ),
    ).toBeInTheDocument();
    expect(within(dialog).queryByText(/until Esoteria/)).not.toBeInTheDocument();
  });
});

describe("the invite link at the website", () => {
  it("is read from the gateway with the website's cookie, and is null where none answers", async () => {
    const invite = {
      link: "https://atlas.esoteria.ai/invite/k3Xq9vTa",
      phone_page: "https://atlas.esoteria.ai/invite/k3Xq9vTa/show",
      places: 10,
      places_left: 10,
      guests: [],
    };
    const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () =>
      Response.json(invite),
    );
    vi.stubGlobal("fetch", fetch);
    const bridge = webBridge();

    expect(await bridge.account.invite()).toEqual(invite);
    expect(fetch).toHaveBeenLastCalledWith("/account/invite", { credentials: "same-origin" });
    fetch.mockResolvedValue(new Response(null, { status: 404 }));
    expect(await bridge.account.invite()).toBeNull();
  });

  it("fails when the gateway can't be reached or errs, so Settings offers Try again", async () => {
    const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();
    vi.stubGlobal("fetch", fetch);
    const bridge = webBridge();

    fetch.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(bridge.account.invite()).rejects.toThrow();
    fetch.mockResolvedValue(new Response(null, { status: 502 }));
    await expect(bridge.account.invite()).rejects.toThrow();
  });

  it("asks for its phone page by email with the website's cookie", async () => {
    const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(
      async () => new Response(null, { status: 202 }),
    );
    vi.stubGlobal("fetch", fetch);

    expect(await webBridge().account.emailInvite()).toBeNull();
    expect(fetch).toHaveBeenLastCalledWith("/account/invite/email", {
      method: "POST",
      credentials: "same-origin",
    });
  });
});

describe("paying and billing at the website", () => {
  it("reads billing and opens Stripe's page at the step asked, with its cookie", async () => {
    const fetch = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async (url) =>
      url === "/account/billing"
        ? Response.json({
            card: null,
            invoices: [],
            can_manage: true,
            answered: true,
            card_box: false,
          })
        : Response.json({ url: "https://billing.stripe.com/p/session/bps_1" }),
    );
    vi.stubGlobal("fetch", fetch);
    const bridge = webBridge();

    expect((await bridge.account.billing())?.can_manage).toBe(true);
    expect(await bridge.account.openBilling("cancel")).toBeNull();
    expect(fetch).toHaveBeenLastCalledWith("/account/billing/stripe", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ to: "cancel" }),
    });
  });

  it("says why Stripe's page didn't open", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({ error: "This plan isn't paid through Stripe." }, { status: 409 }),
      ),
    );

    expect(await webBridge().account.openBilling("card")).toBe(
      "This plan isn't paid through Stripe.",
    );
  });

  it("cancels and keeps the Plan through the gateway, from this page", async () => {
    const fetch = vi.fn(async () => Response.json({ renews: false, until: 1 }));
    vi.stubGlobal("fetch", fetch);
    const bridge = webBridge();

    expect(await bridge.account.cancelPlan("unused")).toBeNull();
    expect(fetch).toHaveBeenLastCalledWith("/account/billing/cancel", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "unused" }),
    });
    expect(await bridge.account.keepPlan()).toBeNull();
    expect(fetch).toHaveBeenLastCalledWith("/account/billing/keep", expect.anything());
  });

  it("starts paying on the Plan's page, which offers each Plan to choose from", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });

    await webBridge().account.startPlan();

    expect(assign).toHaveBeenCalledWith("/plan");
    vi.unstubAllGlobals();
  });

  it("is told when the address turns to #billing without a reload", async () => {
    history.replaceState(null, "", "/");
    const bridge = webBridge();
    const told = vi.fn();
    const stop = bridge.mainWindow.onNavigate(told);

    location.hash = "billing";
    await eventually(() => expect(told).toHaveBeenCalledTimes(1));
    expect(await bridge.mainWindow.takeNavigation()).toEqual({
      section: "settings",
      tab: "billing",
    });
    stop();
  });

  it("back from Stripe at /#billing, opens Settings' Billing once", async () => {
    history.replaceState(null, "", "/#billing");
    const bridge = webBridge();

    expect(await bridge.mainWindow.takeNavigation()).toEqual({
      section: "settings",
      tab: "billing",
    });
    expect(location.hash).toBe("");
    expect(await bridge.mainWindow.takeNavigation()).toBeNull();
  });
});
