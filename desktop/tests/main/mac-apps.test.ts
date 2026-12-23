// Apps on this computer: each ask from the engine becomes one of the Helper's app-* commands.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { DeviceAsk } from "../../src/contract/generated";
import { answerer, DeviceRefused } from "../../src/main/device/asks";
import { type AppsHelper, macApps } from "../../src/main/mac-apps/apps";
import type { HelperRequest } from "../../src/main/helper/client";
import type { HelperReply } from "../../src/main/helper/protocol";

function aHelper(reply: (request: HelperRequest) => HelperReply = () => ({ ok: true })) {
  const asked: HelperRequest[] = [];
  const helper: AppsHelper = {
    request: async (request) => {
      asked.push(request);
      return reply(request);
    },
  };
  return { helper, asked };
}

const CLICK: DeviceAsk = {
  type: "ask",
  id: "1",
  method: "apps.click",
  params: {
    pid: 412,
    window: null,
    element: null,
    snapshot: null,
    x: 300,
    y: 120,
    button: null,
    clicks: null,
  },
};

async function refusedWith(asking: Promise<unknown>): Promise<DeviceRefused> {
  const error: unknown = await asking.then(
    () => undefined,
    (thrown: unknown) => thrown,
  );
  if (!(error instanceof DeviceRefused)) throw new Error("the ask wasn't refused");
  return error;
}

describe("Apps on this computer", () => {
  it("refuses an app action while Apps is switched off here, and never asks the Helper", async () => {
    const { helper, asked } = aHelper();
    const answer = answerer(() => ["mac_files"], macApps(helper));

    const refused = await refusedWith(answer(CLICK));

    expect([refused.code, refused.message]).toEqual([
      "switched_off",
      "Apps is switched off on this computer.",
    ]);
    expect(asked).toEqual([]);
  });

  it("asks the Helper's own command while Apps is on, a field left null left out", async () => {
    const { helper, asked } = aHelper(() => ({ ok: true, via: "ax_press" }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    expect(await answer(CLICK)).toEqual({ via: "ax_press" });
    expect(asked).toEqual([{ cmd: "app-click", pid: 412, x: 300, y: 120 }]);
  });

  it("passes a voice scroll's exact window, snapshot and foreground requirement to the Helper", async () => {
    const { helper, asked } = aHelper(() => ({ ok: true, via: "ax" }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));
    const params = {
      pid: 412,
      expected_bundle_id: "test.reader",
      window: 7,
      element: 6,
      snapshot: "current",
      direction: "down" as const,
      amount: 3,
      front_only: true,
    };
    expect(await answer({ type: "ask", id: "scroll", method: "apps.scroll", params })).toEqual({
      via: "ax",
    });
    expect(asked).toEqual([{ cmd: "app-scroll-front", ...params }]);
  });

  it("keeps an expired scroll target terminal without posting a second event", async () => {
    const { helper, asked } = aHelper(() => ({ ok: false, error: "snapshot_expired" }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));
    const error = await refusedWith(
      answer({
        type: "ask",
        id: "expired",
        method: "apps.scroll",
        params: {
          pid: 412,
          window: 7,
          expected_bundle_id: "test.reader",
          element: 6,
          snapshot: "old",
          direction: "up",
          amount: 1,
          front_only: true,
        },
      }),
    );
    expect(error.code).toBe("changed");
    expect(asked).toHaveLength(1);
  });

  it("gives a drag's start and end as the Helper's from and to", async () => {
    const { helper, asked } = aHelper(() => ({ ok: true, via: "events" }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    await answer({
      type: "ask",
      id: "2",
      method: "apps.drag",
      params: { pid: 412, window: 7, start: { x: 10, y: 20 }, end: { x: 30, y: 40 }, button: null },
    });

    expect(asked).toEqual([
      { cmd: "app-drag", pid: 412, window: 7, from: { x: 10, y: 20 }, to: { x: 30, y: 40 } },
    ]);
  });

  it.each([true, false, undefined])(
    "forwards the Helper's voice scroll capability (%s)",
    async (supported) => {
      const window = { id: 7, title: "Reading", x: 100, y: 80, width: 900, height: 600 };
      const state = {
        app: { name: "Reader", pid: 412, bundle_id: "test.reader", active: true, hidden: false },
        window,
        scale: 1,
        windows: [window],
        snapshot: "fresh",
        elements: [],
        truncated: false,
        ...(supported === undefined ? {} : { front_scroll_supported: supported }),
      };
      const { helper } = aHelper(() => ({ ok: true, ...state }));
      const answer = answerer(() => ["mac_apps"], macApps(helper));
      expect(
        await answer({
          type: "ask",
          id: "read",
          method: "apps.state",
          params: { pid: 412, window: 7, front_only: true, check_scroll_support: true },
        }),
      ).toEqual(state);
      const legacy = await answer({
        type: "ask",
        id: "old-engine",
        method: "apps.state",
        params: { pid: 412, window: 7, front_only: true },
      });
      expect(legacy).not.toHaveProperty("front_scroll_supported");
    },
  );

  it("keeps ordinary scroll requests on the original helper command", async () => {
    const { helper, asked } = aHelper(() => ({ ok: true, via: "ax" }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));
    const params = { pid: 412, window: 7, x: 100, y: 120, direction: "down" as const };
    expect(await answer({ type: "ask", id: "chat", method: "apps.scroll", params })).toEqual({
      via: "ax",
    });
    expect(asked).toEqual([{ cmd: "app-scroll", ...params }]);
  });

  it("answers the window's state and its permissions as the Helper read them", async () => {
    const window = { id: 7, title: "Acme call", x: 100, y: 80, width: 900, height: 600 };
    const state = {
      app: { name: "Notes", pid: 412, bundle_id: "com.apple.Notes", active: false, hidden: false },
      window,
      scale: 1.4,
      windows: [window],
      snapshot: "s1",
      elements: [
        { id: 0, role: "AXWindow", title: "Acme call" },
        {
          id: 1,
          parent: 0,
          role: "AXTextArea",
          value: "Pilot in November",
          settable: true,
          frame: { x: 10, y: 40, width: 800, height: 500 },
          actions: ["AXShowMenu"],
        },
      ],
      focused: 1,
      truncated: false,
    };
    const { helper } = aHelper((request) =>
      request.cmd === "permissions"
        ? { ok: true, accessibility: true, input_monitoring: false, screen_recording: false }
        : { ok: true, ...state },
    );
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    expect(
      await answer({
        type: "ask",
        id: "3",
        method: "apps.state",
        params: { pid: 412, window: null, menus: null },
      }),
    ).toEqual(state);
    expect(await answer({ type: "ask", id: "4", method: "apps.permissions", params: {} })).toEqual({
      accessibility: true,
      screen_recording: false,
    });
  });

  it("refuses a reply in a shape the Helper's contract doesn't give", async () => {
    const { helper } = aHelper(() => ({ ok: true, via: "telepathy" }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    const refused = await refusedWith(answer(CLICK));

    expect(refused.code).toBe("failed");
  });

  it("names Accessibility, or Screen Recording, when the computer withholds it", async () => {
    let missing = "accessibility_denied";
    const { helper } = aHelper(() => ({ ok: false, error: missing }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    const accessibility = await refusedWith(answer(CLICK));
    missing = "screen_recording_denied";
    const screen = await refusedWith(
      answer({
        type: "ask",
        id: "5",
        method: "apps.screenshot",
        params: { pid: 412, window: null },
      }),
    );

    expect(accessibility.code).toBe("accessibility_denied");
    expect(accessibility.message).toContain("turn on Atlas under Accessibility");
    expect(screen.code).toBe("screen_recording_denied");
    expect(screen.message).toContain("turn on Atlas under Screen Recording");
  });

  it("refuses a stale snapshot as changed, and a password field as off-limits", async () => {
    let failure = "snapshot_expired";
    const { helper } = aHelper(() => ({ ok: false, error: failure }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));
    const typing: DeviceAsk = {
      type: "ask",
      id: "6",
      method: "apps.type",
      params: { pid: 412, text: "hunter2", element: 3, snapshot: "s1" },
    };

    const stale = await refusedWith(answer(typing));
    failure = "secure_field";
    const secret = await refusedWith(answer(typing));

    expect([stale.code, secret.code]).toEqual(["changed", "off_limits"]);
    expect(secret.message).toContain("the user types it themselves");
  });

  it("never lists or drives Atlas's own window", async () => {
    const atlas = { name: "Atlas", pid: process.pid, bundle_id: "ai.atlas", active: true };
    const notes = { name: "Notes", pid: 412, bundle_id: "com.apple.Notes", active: false };
    const { helper, asked } = aHelper((request) =>
      request.cmd === "app-list"
        ? { ok: true, apps: [atlas, notes].map((app) => ({ ...app, hidden: false })) }
        : request.cmd === "app-resolve"
          ? { ok: true, app: { ...atlas, hidden: false }, launched: false }
          : { ok: true, via: "ax_press" },
    );
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    const listed = await answer({ type: "ask", id: "7", method: "apps.list", params: {} });
    const found = await refusedWith(
      answer({
        type: "ask",
        id: "8",
        method: "apps.resolve",
        params: { name: "Atlas", bundle_id: null, launch: null },
      }),
    );
    const clicked = await refusedWith(
      answer({ ...CLICK, params: { ...CLICK.params, pid: process.pid } }),
    );

    expect(listed).toEqual({ apps: [{ ...notes, hidden: false }] });
    expect([found.code, clicked.code]).toEqual(["off_limits", "off_limits"]);
    expect(asked.map((request) => request.cmd)).toEqual(["app-list", "app-resolve"]);
  });

  it("says every failure the contract lists for an app command in its own words", async () => {
    let failure = "";
    const { helper } = aHelper(() => ({ ok: false, error: failure }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));
    const codes = appCommandErrors();
    expect(codes).toContain("elevated_window");

    const generic: string[] = [];
    for (const code of codes) {
      failure = code;
      if ((await refusedWith(answer(CLICK))).message.includes(`(${code})`)) generic.push(code);
    }

    expect(generic, "add each to REFUSALS in src/main/mac-apps/apps.ts").toEqual([]);
  });

  it("refuses an administrator's window, a held modifier and a stuck app in Windows's words", async () => {
    let failure = "elevated_window";
    const { helper } = aHelper(() => ({ ok: false, error: failure }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    const elevated = await refusedWith(answer(CLICK));
    failure = "modifiers_unsupported";
    const modifiers = await refusedWith(
      answer({ type: "ask", id: "9", method: "apps.key", params: { pid: 412, key: "ctrl+s" } }),
    );
    failure = "automation_failed";
    const stuck = await refusedWith(answer(CLICK));

    expect([elevated.code, modifiers.code, stuck.code]).toEqual([
      "off_limits",
      "bad_request",
      "unconfirmed",
    ]);
    expect(elevated.message).toContain("as administrator");
    expect(modifiers.message).toContain("Ctrl");
    expect(stuck.message).toContain("look before trying again");
    for (const refused of [elevated, modifiers, stuck])
      expect(refused.message).not.toContain("System Settings");
  });

  it("says an app still busy with an earlier request did nothing, unlike one that just ran late", async () => {
    let failure = "app_not_responding";
    const { helper } = aHelper(() => ({ ok: false, error: failure }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    const busy = await refusedWith(answer(CLICK));
    failure = "automation_failed";
    const late = await refusedWith(answer(CLICK));

    expect(busy.code).toBe("failed");
    expect(busy.message).toContain("nothing was done");
    expect(busy.message).not.toContain("may or may not");
    expect(late.message).toContain("may or may not");
  });

  it("says a readback that differs in words that fit a click or a scroll, not only a field", async () => {
    const { helper } = aHelper(() => ({ ok: false, error: "not_confirmed" }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    const clicked = await refusedWith(answer(CLICK));

    expect(clicked.code).toBe("failed");
    expect(clicked.message).not.toContain("field");
    expect(clicked.message).toContain("look before trying again");
  });

  it("refuses Linux session errors (Wayland, AT-SPI2, missing display) in Linux-appropriate words", async () => {
    let failure = "wayland_unsupported";
    const { helper } = aHelper(() => ({ ok: false, error: failure }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    const wayland = await refusedWith(answer(CLICK));
    failure = "atspi_unavailable";
    const atspi = await refusedWith(answer(CLICK));
    failure = "display_unavailable";
    const display = await refusedWith(answer(CLICK));

    expect([wayland.code, atspi.code, display.code]).toEqual([
      "off_limits",
      "accessibility_denied",
      "failed",
    ]);
    expect(wayland.message).toContain("Wayland");
    expect(atspi.message).toContain("AT-SPI2");
    expect(display.message).toContain("DISPLAY");
    for (const refused of [wayland, atspi, display])
      expect(refused.message).not.toContain("System Settings");
  });

  it("surfaces a running app through app-focus and refuses Atlas's own window", async () => {
    const window = { id: 9, title: "Spotify Free", x: 73, y: 46, width: 1313, height: 765 };
    const focused = {
      app: {
        name: "Spotify",
        pid: 86848,
        bundle_id: "com.spotify.client",
        checks_bundle_id: true,
        active: true,
        hidden: false,
      },
      window,
      windows: [window],
    };
    const { helper, asked } = aHelper(() => ({ ok: true, ...focused }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));

    const result = await answer({
      type: "ask",
      id: "10",
      method: "apps.focus",
      params: { pid: 86848, expected_bundle_id: "com.spotify.client", window: null },
    });
    const own = await refusedWith(
      answer({
        type: "ask",
        id: "11",
        method: "apps.focus",
        params: { pid: process.pid, expected_bundle_id: null, window: null },
      }),
    );

    expect(result).toEqual(focused);
    expect(asked).toEqual([
      { cmd: "app-focus", pid: 86848, expected_bundle_id: "com.spotify.client" },
    ]);
    expect(own.code).toBe("off_limits");
  });

  it("distinguishes minimized windows, windows on another desktop, and no open window", async () => {
    let failure = "window_on_other_space";
    const { helper } = aHelper(() => ({ ok: false, error: failure }));
    const answer = answerer(() => ["mac_apps"], macApps(helper));
    const look: DeviceAsk = {
      type: "ask",
      id: "12",
      method: "apps.screenshot",
      params: { pid: 86848, window: null },
    };

    const otherSpace = await refusedWith(answer(look));
    failure = "window_minimized";
    const minimized = await refusedWith(answer(look));
    failure = "no_window";
    const closed = await refusedWith(answer(look));

    expect([otherSpace.code, minimized.code, closed.code]).toEqual([
      "not_found",
      "not_found",
      "not_found",
    ]);
    expect(otherSpace.message).toContain("another desktop");
    expect(otherSpace.message).toContain("FocusComputerApp");
    expect(minimized.message).toContain("minimized");
    expect(minimized.message).toContain("FocusComputerApp");
    expect(closed.message).toContain("FocusComputerApp");
  });
});

function appCommandErrors(): string[] {
  const contract = readFileSync(new URL("../../native/contract.md", import.meta.url), "utf8");
  const rows = contract.split("\n").filter((line) => line.startsWith("| `app-"));
  const codes = rows.flatMap((row) => {
    const errors = (row.split("|").at(-2) ?? "").replaceAll(/\([^)]*\)/g, "");
    return [...errors.matchAll(/`([a-z_]+)`/g)].map((found) => found[1] ?? "");
  });
  return [...new Set(codes)].sort();
}
