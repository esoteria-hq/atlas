import { describe, expect, it } from "bun:test";
import type { DeviceRefusalCode, ScreenRect } from "../../src/contract/generated";
import { DeviceRefused } from "../../src/main/device/asks";
import type { HelperRequest } from "../../src/main/helper/client";
import type { HelperReply } from "../../src/main/helper/protocol";
import { abortChordFor } from "../../src/main/screen-control/abort";
import { createScreenControlHandlers } from "../../src/main/screen-control/handlers";
import { ScreenLeaseManager } from "../../src/main/screen-control/lease";

function makeHarness(options?: {
  atlasRects?: ScreenRect[];
  alwaysOnTopRects?: ScreenRect[];
  atlasFocused?: boolean;
  helperReply?: (req: HelperRequest) => HelperReply;
}) {
  let now = 1_000_000;
  let atlasRects: ScreenRect[] = options?.atlasRects ?? [
    { x: 100, y: 100, width: 400, height: 300 },
  ];
  const alwaysOnTopRects: ScreenRect[] = options?.alwaysOnTopRects ?? [];
  let atlasFocused = options?.atlasFocused ?? false;
  const helperCalls: HelperRequest[] = [];
  const syntheticPoints: Array<{ x: number; y: number }> = [];
  let obsSeq = 0;

  const leases = new ScreenLeaseManager({ now: () => now });
  const handlers = createScreenControlHandlers({
    leases,
    helper: {
      request: async (req) => {
        helperCalls.push(req);
        if (options?.helperReply) return options.helperReply(req);
        if (req.cmd === "screen-screenshot") {
          return {
            ok: true,
            image: { media_type: "image/jpeg", data: "ZmFrZQ==" },
            width: 1400,
            height: 875,
            screen_bounds: { x: 0, y: 0, width: 1440, height: 900 },
            scale: 1400 / 1440,
          };
        }
        if (req.cmd === "screen-hit-test") {
          return { ok: true, app: "Notes", pid: 4242, role: "AXButton", title: "Next" };
        }
        return { ok: true, via: "events" };
      },
    },
    windows: {
      visibleRects: () => atlasRects,
      alwaysOnTopRects: () => alwaysOnTopRects,
      isAnyFocused: () => atlasFocused,
    },
    noteSyntheticPointer: (x, y) => syntheticPoints.push({ x, y }),
    newObservationId: () => `obs-${++obsSeq}`,
    atlasPid: 9999,
  });

  const startLease = (leaseId = "lease-1", ttlSeconds = 600) =>
    leases.start({ lease_id: leaseId, task_id: "task-1", ttl_seconds: ttlSeconds });

  return {
    leases,
    handlers,
    helperCalls,
    syntheticPoints,
    startLease,
    advanceMs: (ms: number) => {
      now += ms;
    },
    setAtlasFocused: (focused: boolean) => {
      atlasFocused = focused;
    },
    setAtlasRects: (rects: ScreenRect[]) => {
      atlasRects = rects;
    },
  };
}

async function expectRefusedCode(
  promise: Promise<unknown>,
  code: DeviceRefusalCode,
): Promise<void> {
  let caught: unknown;
  try {
    await promise;
  } catch (err) {
    caught = err;
  }
  expect(caught).toBeInstanceOf(DeviceRefused);
  expect((caught as DeviceRefused).code).toBe(code);
}

describe("foreground screen-control handlers and self-click guard", () => {
  it("blocks pointer actions inside focused or always-on-top Atlas window rects before calling the helper", async () => {
    const h = makeHarness({
      atlasRects: [{ x: 100, y: 100, width: 400, height: 300 }],
      atlasFocused: true,
    });
    h.startLease();

    // Inside [100..500, 100..400]
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 250,
        y: 200,
        button: "left",
        clicks: 1,
      }),
      "atlas_window_blocked",
    );
    await expectRefusedCode(
      h.handlers["screen.move"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 100,
        y: 100,
      }),
      "atlas_window_blocked",
    );
    await expectRefusedCode(
      h.handlers["screen.scroll"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 499,
        y: 399,
        direction: "down",
        amount: 3,
      }),
      "atlas_window_blocked",
    );
    await expectRefusedCode(
      h.handlers["screen.drag"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        start: { x: 20, y: 20 },
        end: { x: 200, y: 200 },
        button: "left",
      }),
      "atlas_window_blocked",
    );
    await expectRefusedCode(
      h.handlers["screen.hit_test"]({ lease_id: "lease-1", x: 150, y: 150 }),
      "atlas_window_blocked",
    );
    // Helper was never invoked for any blocked Atlas coordinate.
    expect(h.helperCalls).toHaveLength(0);

    // Outside Atlas window rects succeeds and records synthetic pointer anchor.
    const clicked = await h.handlers["screen.click"]({
      lease_id: "lease-1",
      observation_id: "obs-1",
      x: 600,
      y: 500,
      button: "left",
      clicks: 1,
    });
    expect(clicked.via).toBe("events");
    expect(h.helperCalls).toHaveLength(1);
    expect(h.syntheticPoints).toEqual([{ x: 600, y: 500 }]);
  });

  it("allows pointer actions on a foreground app covering an unfocused Atlas window, while still blocking exposed Atlas or unknown targets", async () => {
    const h = makeHarness({
      atlasRects: [
        { x: 100, y: 100, width: 400, height: 300 },
        { x: 435, y: 839, width: 600, height: 14 },
      ],
      alwaysOnTopRects: [{ x: 435, y: 839, width: 600, height: 14 }],
      atlasFocused: false,
      helperReply: (req) => {
        if (req.cmd === "screen-hit-test") {
          if (req["x"] === 250 && req["y"] === 200) {
            return { ok: true, app: "Spotify", pid: 57499, role: "AXButton", title: "Play" };
          }
          if (req["x"] === 105 && req["y"] === 105) {
            return { ok: true, app: "Atlas", pid: 9999, role: "AXWindow", title: "Atlas" };
          }
          return { ok: true };
        }
        return { ok: true, via: "events" };
      },
    });
    h.startLease();

    // Spotify is in front of the unfocused Atlas main window at (250, 200) -> allowed.
    const hit = await h.handlers["screen.hit_test"]({ lease_id: "lease-1", x: 250, y: 200 });
    expect(hit.app).toBe("Spotify");
    expect(hit.is_atlas).toBe(false);

    const clicked = await h.handlers["screen.click"]({
      lease_id: "lease-1",
      observation_id: "obs-1",
      x: 250,
      y: 200,
      button: "left",
      clicks: 1,
    });
    expect(clicked.via).toBe("events");

    // Exposed corner of unfocused Atlas window at (105, 105) -> blocked.
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 105,
        y: 105,
        button: "left",
        clicks: 1,
      }),
      "atlas_window_blocked",
    );

    // Unidentifiable target (no pid) inside Atlas rect at (300, 300) -> fails closed.
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 300,
        y: 300,
        button: "left",
        clicks: 1,
      }),
      "atlas_window_blocked",
    );

    // Always-on-top Capsule at (500, 845) -> blocked immediately without helper hit-test.
    const callsBeforeCapsule = h.helperCalls.length;
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 500,
        y: 845,
        button: "left",
        clicks: 1,
      }),
      "atlas_window_blocked",
    );
    expect(h.helperCalls).toHaveLength(callsBeforeCapsule);
  });

  it("blocks keyboard input while an Atlas window is focused and allows it otherwise", async () => {
    const h = makeHarness({ atlasFocused: true });
    h.startLease();

    await expectRefusedCode(
      h.handlers["screen.key"]({ lease_id: "lease-1", observation_id: "obs-1", key: "return" }),
      "atlas_window_blocked",
    );
    await expectRefusedCode(
      h.handlers["screen.type"]({ lease_id: "lease-1", observation_id: "obs-1", text: "hello" }),
      "atlas_window_blocked",
    );
    expect(h.helperCalls).toHaveLength(0);

    h.setAtlasFocused(false);
    await h.handlers["screen.key"]({
      lease_id: "lease-1",
      observation_id: "obs-1",
      key: "cmd+space",
    });
    await h.handlers["screen.type"]({
      lease_id: "lease-1",
      observation_id: "obs-1",
      text: "Safari",
    });
    expect(h.helperCalls.map((c) => c.cmd)).toEqual(["screen-key", "screen-type"]);
  });

  it("passes Atlas window rects to screen-screenshot and blocks Atlas PID from hit-test", async () => {
    const h = makeHarness({
      atlasRects: [{ x: 10, y: 20, width: 300, height: 200 }],
      helperReply: (req) => {
        if (req.cmd === "screen-hit-test") {
          return { ok: true, app: "Atlas", pid: 9999, role: "AXButton", title: "Allow" };
        }
        return {
          ok: true,
          image: { media_type: "image/jpeg", data: "ZmFrZQ==" },
          width: 1400,
          height: 875,
          screen_bounds: { x: 0, y: 0, width: 1440, height: 900 },
          scale: 1400 / 1440,
        };
      },
    });
    h.startLease();

    const shot = await h.handlers["screen.screenshot"]({ lease_id: "lease-1", atlas_rects: [] });
    expect(shot.observation_id).toBe("obs-1");
    expect(shot.excluded_rects).toEqual([{ x: 10, y: 20, width: 300, height: 200 }]);
    expect(h.helperCalls[0]).toEqual({
      cmd: "screen-screenshot",
      atlas_rects: [{ x: 10, y: 20, width: 300, height: 200 }],
      atlas_pid: 9999,
    });

    await expectRefusedCode(
      h.handlers["screen.hit_test"]({ lease_id: "lease-1", x: 600, y: 600 }),
      "atlas_window_blocked",
    );
  });

  it("enforces active lease token across expiry, suspension on card open, and user abort", async () => {
    const h = makeHarness({ atlasRects: [] });
    await expectRefusedCode(
      h.handlers["screen.screenshot"]({ lease_id: "lease-1", atlas_rects: [] }),
      "lease_expired",
    );

    h.startLease("lease-1", 60);
    h.leases.suspend({ lease_id: "lease-1", reason: "approval_card" });
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 50,
        y: 50,
        button: "left",
        clicks: 1,
      }),
      "lease_expired",
    );

    h.leases.resume({ lease_id: "lease-1" });
    await h.handlers["screen.click"]({
      lease_id: "lease-1",
      observation_id: "obs-1",
      x: 50,
      y: 50,
      button: "left",
      clicks: 1,
    });
    expect(h.helperCalls).toHaveLength(1);

    h.leases.abort("hotkey");
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 50,
        y: 50,
        button: "left",
        clicks: 1,
      }),
      "user_aborted",
    );

    h.startLease("lease-2", 10);
    h.advanceMs(15_000);
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-2",
        observation_id: "obs-1",
        x: 50,
        y: 50,
        button: "left",
        clicks: 1,
      }),
      "lease_expired",
    );
  });

  it("maps native helper refusals including secure_input and elevated_window", async () => {
    let errorCode = "secure_input";
    const h = makeHarness({
      atlasRects: [],
      helperReply: () => ({ ok: false, error: errorCode }),
    });
    h.startLease();

    await expectRefusedCode(
      h.handlers["screen.type"]({ lease_id: "lease-1", observation_id: "obs-1", text: "secret" }),
      "secure_input",
    );
    errorCode = "elevated_window";
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 400,
        y: 300,
        button: "left",
        clicks: 1,
      }),
      "elevated_window",
    );
    errorCode = "accessibility_denied";
    await expectRefusedCode(
      h.handlers["screen.click"]({
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 400,
        y: 300,
        button: "left",
        clicks: 1,
      }),
      "accessibility_denied",
    );
  });

  it("maps Linux Wayland, display, and AT-SPI2 helper refusals to clear explanations", async () => {
    let errorCode = "wayland_unsupported";
    const h = makeHarness({
      atlasRects: [],
      helperReply: () => ({ ok: false, error: errorCode }),
    });
    h.startLease();

    for (const [code, snippet] of [
      ["wayland_unsupported", "X11"],
      ["display_unavailable", "X11 display"],
      ["atspi_unavailable", "AT-SPI2"],
    ] as const) {
      errorCode = code;
      let caught: unknown;
      try {
        await h.handlers["screen.screenshot"]({ lease_id: "lease-1", atlas_rects: [] });
      } catch (err) {
        caught = err;
      }
      expect(caught).toBeInstanceOf(DeviceRefused);
      expect((caught as DeviceRefused).code).toBe("failed");
      expect((caught as DeviceRefused).message).toContain(snippet);
    }
  });

  it("uses Ctrl+Alt+Esc on Windows so the abort chord never collides with Task Manager", () => {
    expect(abortChordFor("win32")).toBe("Control+Alt+Escape");
    expect(abortChordFor("darwin")).toBe("CommandOrControl+Shift+Escape");
    expect(abortChordFor("linux")).toBe("CommandOrControl+Shift+Escape");
  });
});
