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
        if (req.cmd === "frontmost") return { ok: true, app: "Notes", pid: 4242 };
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

  // The lease starts with one look already taken, "obs-1", by a helper that checks the screen.
  const startLease = (leaseId = "lease-1", ttlSeconds = 600) => {
    const lease = leases.start({ lease_id: leaseId, task_id: "task-1", ttl_seconds: ttlSeconds });
    leases.observe(leaseId, { id: "obs-1", helperChecks: true, frontPid: null });
    return lease;
  };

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

  it("drops an image if an Atlas window moves while the helper is capturing", async () => {
    const h = makeHarness();
    h.startLease();
    const shot = h.handlers["screen.screenshot"]({ lease_id: "lease-1", atlas_rects: [] });
    h.setAtlasRects([{ x: 5, y: 10, width: 500, height: 200 }]);
    await expectRefusedCode(shot, "failed");
  });

  it("rejects invalid helper masks instead of silently returning an unprotected observation", async () => {
    const h = makeHarness({
      helperReply: () => ({
        ok: true,
        image: { media_type: "image/jpeg", data: "ZmFrZQ==" },
        width: 1200,
        height: 700,
        screen_bounds: { x: 0, y: 0, width: 1200, height: 700 },
        scale: 1,
        excluded_rects: [{ x: 2, y: 2, width: -10, height: 3 }],
      }),
    });
    h.startLease();
    await expectRefusedCode(
      h.handlers["screen.screenshot"]({ lease_id: "lease-1", atlas_rects: [] }),
      "failed",
    );
  });

  it("passes Atlas window rects to screen-screenshot and blocks Atlas PID from hit-test", async () => {
    const h = makeHarness({
      atlasRects: [{ x: 10, y: 20, width: 300, height: 200 }],
      helperReply: (req) => {
        if (req.cmd === "screen-hit-test") {
          return { ok: true, app: "Atlas", pid: 9999, role: "AXButton", title: "Allow" };
        }
        if (req.cmd === "frontmost") return { ok: true, app: "Notes", pid: 4242 };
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
    expect(h.helperCalls.find(({ cmd }) => cmd !== "frontmost")).toEqual({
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

  it("drops a pending click when the user takes over during the live hit test", async () => {
    const h = makeHarness();
    h.startLease();
    const click = h.handlers["screen.click"]({
      lease_id: "lease-1",
      observation_id: "obs-1",
      x: 140,
      y: 150,
      button: "left",
      clicks: 1,
    });
    h.leases.abort("physical_input");
    await expectRefusedCode(click, "user_aborted");
    expect(h.helperCalls.map((one) => one.cmd)).toEqual(["screen-hit-test"]);
    expect(h.syntheticPoints).toHaveLength(0);
  });

  it("keeps a card suspension from reviving a pending drag, even after resume", async () => {
    const h = makeHarness();
    h.startLease();
    const drag = h.handlers["screen.drag"]({
      lease_id: "lease-1",
      observation_id: "obs-1",
      start: { x: 140, y: 150 },
      end: { x: 150, y: 240 },
      button: "left",
    });
    h.leases.suspend({ lease_id: "lease-1", reason: "approval_card" });
    h.leases.resume({ lease_id: "lease-1" });
    await expectRefusedCode(drag, "lease_expired");
    expect(h.helperCalls.map((one) => one.cmd)).toEqual(["screen-hit-test"]);
  });

  it("checks Atlas focus at dispatch when a previously covered window comes forward", async () => {
    const h = makeHarness();
    h.startLease();
    const move = h.handlers["screen.move"]({
      lease_id: "lease-1",
      observation_id: "obs-1",
      x: 140,
      y: 150,
    });
    h.setAtlasFocused(true);
    await expectRefusedCode(move, "atlas_window_blocked");
    expect(h.syntheticPoints).toHaveLength(0);
  });

  it("honors cancellation while the helper is checking the scroll target", async () => {
    const h = makeHarness();
    h.startLease();
    const pending = new AbortController();
    const scroll = h.handlers["screen.scroll"](
      {
        lease_id: "lease-1",
        observation_id: "obs-1",
        x: 140,
        y: 150,
        direction: "down",
        amount: 3,
      },
      pending.signal,
    );
    pending.abort();
    await expectRefusedCode(scroll, "user_aborted");
    expect(h.helperCalls.map((one) => one.cmd)).toEqual(["screen-hit-test"]);
    expect(h.syntheticPoints).toHaveLength(0);
  });

  it("discards a late screenshot and target metadata when Stop interrupts capture", async () => {
    const h = makeHarness();
    h.startLease();
    const shot = h.handlers["screen.screenshot"]({ lease_id: "lease-1", atlas_rects: [] });
    const hit = h.handlers["screen.hit_test"]({ lease_id: "lease-1", x: 404, y: 202 });
    h.leases.abort("stop_button");
    await expectRefusedCode(shot, "user_aborted");
    await expectRefusedCode(hit, "user_aborted");
  });

  it("ends an active lease on loss of screen recording access", async () => {
    const h = makeHarness({ helperReply: () => ({ ok: false, error: "screen_recording_denied" }) });
    h.startLease();
    await expectRefusedCode(
      h.handlers["screen.screenshot"]({ lease_id: "lease-1", atlas_rects: [] }),
      "screen_recording_denied",
    );
    expect(h.leases.isActive()).toBe(false);
  });

  describe("acts only on what the newest look saw", () => {
    const lease = { lease_id: "lease-1" };
    const inputs = (observation_id: string) => {
      const on = { ...lease, observation_id };
      return [
        ["screen.click", { ...on, x: 700, y: 700, button: "left", clicks: 1 }],
        [
          "screen.drag",
          { ...on, start: { x: 700, y: 700 }, end: { x: 720, y: 700 }, button: "left" },
        ],
        ["screen.move", { ...on, x: 700, y: 700 }],
        ["screen.scroll", { ...on, x: 700, y: 700, direction: "down", amount: 3 }],
        ["screen.key", { ...on, key: "return" }],
        ["screen.type", { ...on, text: "draft" }],
      ] as const;
    };
    type Harness = ReturnType<typeof makeHarness>;
    const act = (h: Harness, [method, params]: ReturnType<typeof inputs>[number]) =>
      (h.handlers[method] as (params: unknown) => Promise<unknown>)(params);
    const sent = (h: Harness) =>
      h.helperCalls.filter(({ cmd }) => !["screen-screenshot", "frontmost"].includes(cmd));
    const picture = {
      ok: true as const,
      image: { media_type: "image/jpeg", data: "ZmFrZQ==" },
      width: 1400,
      height: 875,
      screen_bounds: { x: 0, y: 0, width: 1440, height: 900 },
      scale: 1400 / 1440,
    };

    it("refuses every input on an observation it never issued or has replaced", async () => {
      const h = makeHarness();
      h.startLease();
      const first = await h.handlers["screen.screenshot"](lease);
      await h.handlers["screen.screenshot"](lease);
      for (const id of ["never-issued", first.observation_id])
        for (const input of inputs(id)) await expectRefusedCode(act(h, input), "changed");
      expect(sent(h)).toEqual([]);
    });

    it("has nothing to act on after a look that failed", async () => {
      const h = makeHarness({ helperReply: () => ({ ok: false, error: "capture_failed" }) });
      h.startLease();
      await expectRefusedCode(h.handlers["screen.screenshot"](lease), "failed");
      for (const input of inputs("obs-1")) await expectRefusedCode(act(h, input), "changed");
      expect(sent(h)).toEqual([]);
    });

    it("names the look to a helper that compares the screen, and passes on its refusal", async () => {
      let changed = false;
      const h = makeHarness({
        helperReply: ({ cmd }) => {
          if (cmd === "screen-screenshot") return { ...picture, observation_id: "seen" };
          return changed ? { ok: false, error: "target_changed" } : { ok: true, via: "events" };
        },
      });
      h.startLease();
      await h.handlers["screen.screenshot"](lease);
      for (const input of inputs("seen")) await act(h, input);
      expect(sent(h).map((call) => call["observation_id"])).toEqual(Array(6).fill("seen"));
      changed = true;
      for (const input of inputs("seen")) await expectRefusedCode(act(h, input), "changed");
    });

    it("compares the front app itself before keys when the helper can't", async () => {
      let front: number | null = 10;
      const h = makeHarness({
        helperReply: ({ cmd }) => {
          if (cmd === "screen-screenshot") return picture;
          if (cmd !== "frontmost") return { ok: true, via: "events" };
          return front === null
            ? { ok: false, error: "no_frontmost_app" }
            : { ok: true, app: "Notes", pid: front };
        },
      });
      h.startLease();
      const { observation_id: id } = await h.handlers["screen.screenshot"](lease);
      const keys = inputs(id).slice(4);
      for (const input of keys) await act(h, input);
      expect(sent(h).map(({ cmd }) => cmd)).toEqual(["screen-key", "screen-type"]);
      for (front of [20, null])
        for (const input of keys) await expectRefusedCode(act(h, input), "changed");
      expect(sent(h)).toHaveLength(2);
    });
  });

  it("takes no look it can't tie to one app when the helper can't compare", async () => {
    const picture = {
      ok: true as const,
      image: { media_type: "image/jpeg", data: "ZmFrZQ==" },
      width: 1400,
      height: 875,
      screen_bounds: { x: 0, y: 0, width: 1440, height: 900 },
      scale: 1400 / 1440,
    };
    const app = (pid: number): HelperReply => ({ ok: true, pid });
    const none: HelperReply = { ok: false, error: "no_frontmost_app" };
    const lost: HelperReply = { ok: false, error: "helper_timeout" };
    for (const [before, after, taken] of [
      [app(1), app(1), true],
      [none, none, true],
      [app(1), app(2), false],
      [app(1), none, false],
      [lost, lost, false],
      [app(1), lost, false],
    ] as const) {
      const fronts = [before, after];
      const h = makeHarness({
        helperReply: ({ cmd }) => (cmd === "frontmost" ? (fronts.shift() ?? lost) : picture),
      });
      h.startLease();
      const look = h.handlers["screen.screenshot"]({ lease_id: "lease-1" });
      if (!taken) await expectRefusedCode(look, "failed");
      else {
        const { observation_id } = await look;
        // Not knowing what is in front now is no reason to type.
        await expectRefusedCode(
          h.handlers["screen.type"]({ lease_id: "lease-1", observation_id, text: "draft" }),
          "failed",
        );
        expect(h.helperCalls.some(({ cmd }) => cmd === "screen-type")).toBe(false);
      }
    }
  });

  it("notes where the pointer went only once it went there", async () => {
    let refuse = true;
    const h = makeHarness({
      helperReply: () =>
        refuse ? { ok: false, error: "target_changed" } : { ok: true, via: "events" },
    });
    h.startLease();
    const on = { lease_id: "lease-1", observation_id: "obs-1" };
    const act = [
      () => h.handlers["screen.click"]({ ...on, x: 900, y: 600, button: "left", clicks: 1 }),
      () => h.handlers["screen.move"]({ ...on, x: 901, y: 600 }),
      () => h.handlers["screen.scroll"]({ ...on, x: 902, y: 600, direction: "down", amount: 3 }),
      () =>
        h.handlers["screen.drag"]({
          ...on,
          start: { x: 700, y: 600 },
          end: { x: 903, y: 600 },
          button: "left",
        }),
    ];
    for (const input of act) await expectRefusedCode(input(), "changed");
    expect(h.syntheticPoints).toEqual([]);
    refuse = false;
    for (const input of act) await input();
    expect(h.syntheticPoints.map(({ x }) => x)).toEqual([900, 901, 902, 903]);
  });

  it("ends the lease when the helper says the user took over", async () => {
    const h = makeHarness({ helperReply: () => ({ ok: false, error: "user_aborted" }) });
    h.startLease();
    await expectRefusedCode(
      h.handlers["screen.key"]({ lease_id: "lease-1", observation_id: "obs-1", key: "return" }),
      "user_aborted",
    );
    expect(h.leases.hasLease()).toBe(false);
    expect(h.leases.abortedReason("lease-1")).toBe("physical_input");
  });

  it("uses Ctrl+Alt+Esc on Windows so the abort chord never collides with Task Manager", () => {
    expect(abortChordFor("win32")).toBe("Control+Alt+Escape");
    expect(abortChordFor("darwin")).toBe("CommandOrControl+Shift+Escape");
    expect(abortChordFor("linux")).toBe("CommandOrControl+Shift+Escape");
  });
});
