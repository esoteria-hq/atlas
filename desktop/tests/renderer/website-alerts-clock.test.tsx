// The website's notifications (the browser's own while its tab is open but not in front, asked for
// from a click in Settings), its clock (the browser's zone said each time its socket opens), and a
// download (the browser's own).
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TaskNotification } from "../../src/contract/generated";
import type { BrowserAlertsBridge } from "../../src/preload/bridge";
import { webAlerts } from "../../web/alerts";
import { webBridge } from "../../web/bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, settingsTo } from "./open-main-window";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const NOTICE = {
  id: "n-1",
  kind: "approval",
  heading: "Email to priya@acme.com: Contract",
  session_id: "s-1",
} as TaskNotification;

/** The browser's Notification, allowed, recording each one shown. */
function browserNotifications(permission: NotificationPermission = "granted") {
  const shown: { title: string; options: NotificationOptions; alert: { onclick?: () => void } }[] =
    [];
  class FakeNotification {
    static permission = permission;
    onclick: (() => void) | null = null;
    constructor(title: string, options: NotificationOptions) {
      shown.push({ title, options, alert: this as { onclick?: () => void } });
    }
    close() {}
  }
  vi.stubGlobal("Notification", FakeNotification);
  return shown;
}

const tabIs = (state: DocumentVisibilityState) =>
  vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);

describe("the website's notifications", () => {
  it("copies bounded text through the web bridge, leaving paste to the browser", async () => {
    await openMainWindow({ platform: "web" });
    const clipboard = webBridge().clipboard;
    expect(await clipboard?.writeText("fixture callback URL")).toBe(true);
    expect(await navigator.clipboard.readText()).toBe("fixture callback URL");
    expect(await clipboard?.writeText("x".repeat(16_385))).toBe(false);
    expect(await navigator.clipboard.readText()).toBe("fixture callback URL");
  });
  it("the browser shows one while Atlas's tab is out of sight, and a click opens its card", async () => {
    const shown = browserNotifications();
    tabIs("hidden");
    const alerts = webAlerts(async () => "website-1");
    const opened = vi.fn();
    alerts.onOpen(opened);

    expect(await alerts.show(NOTICE)).toBe(true);
    const [one] = shown;
    expect(one?.title).toBe("Needs your yes");
    expect(one?.options).toMatchObject({ body: NOTICE.heading, tag: "n-1" });
    one?.alert.onclick?.();
    expect(opened).toHaveBeenCalledWith(NOTICE);
  });

  it("in front, the tab says it itself", async () => {
    browserNotifications();
    tabIs("visible");

    expect(await webAlerts(async () => "website-1").show(NOTICE)).toBe(false);
  });

  it("without the browser's leave, the tab says it itself", async () => {
    browserNotifications("default");
    tabIs("hidden");

    expect(await webAlerts(async () => "website-1").show(NOTICE)).toBe(false);
  });

  it("Settings › Account asks the browser from the user's click", async () => {
    let state: ReturnType<BrowserAlertsBridge["state"]> = "prompt";
    const browserAlerts: BrowserAlertsBridge = {
      state: () => state,
      ask: vi.fn(async () => (state = "granted" as const)),
    };
    const { user } = await openMainWindow({ platform: "web", bridge: { browserAlerts } });
    const account = await settingsTo(user, "Account");
    const notifications = within(account).getByRole("region", { name: "Notifications" });

    await user.click(within(notifications).getByRole("button", { name: "Allow notifications" }));

    expect(browserAlerts.ask).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("On in this browser")).toBeInTheDocument();
  });
});

describe("the website's clock", () => {
  it("says the browser's zone once its socket opens", async () => {
    const engine = new FakeEngine();
    await openMainWindow({ engine, platform: "web" });

    await waitFor(() =>
      expect(engine.clocks).toEqual([Intl.DateTimeFormat().resolvedOptions().timeZone]),
    );
  });

  it("the desktop's computer says it on its device line instead", async () => {
    const engine = new FakeEngine();
    await openMainWindow({ engine });
    await screen.findByRole("navigation", { name: "Atlas" });

    expect(engine.clocks).toEqual([]);
  });
});

describe("a download at the website", () => {
  it("is the browser's own, under the file's name", async () => {
    const made = vi.fn(() => "blob:atlas/1");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: made, revokeObjectURL: vi.fn() }));
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      expect(this.download).toBe("Atlas export.json");
    });

    expect(await webBridge().files.saveToDownloads("Atlas export.json", new Uint8Array([1]))).toBe(
      "Atlas export.json",
    );
    expect(clicked).toHaveBeenCalledTimes(1);
    expect(within(document.body).queryByRole("link")).toBeNull();
  });
});
