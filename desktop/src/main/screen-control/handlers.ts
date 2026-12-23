// Foreground full-desktop handlers (`screen.screenshot`, `screen.click`, `screen.drag`,
// `screen.move`, `screen.scroll`, `screen.key`, `screen.type`, `screen.hit_test`) with active lease
// validation and a strict self-click / self-focus barrier around Atlas's own windows.
import { randomUUID } from "node:crypto";
import { BrowserWindow, screen } from "electron";
import type {
  DeviceMethods,
  DeviceRefusalCode,
  ScreenActedResult,
  ScreenHitTestResult,
  ScreenRect,
  ScreenScreenshotResult,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import type { HelperRequest } from "../helper/client";
import type { HelperReply } from "../helper/protocol";
import type { ScreenLeaseManager, ScreenObservation } from "./lease";

export type ScreenActionMethod = Extract<
  keyof DeviceMethods,
  | "screen.screenshot"
  | "screen.click"
  | "screen.drag"
  | "screen.move"
  | "screen.scroll"
  | "screen.key"
  | "screen.type"
  | "screen.hit_test"
>;

interface ScreenHelper {
  request(request: HelperRequest): Promise<HelperReply>;
}

export interface AtlasWindowState {
  visibleRects(): ScreenRect[];
  /** Visible always-on-top Atlas windows (e.g. the floating Capsule) that sit above normal apps. */
  alwaysOnTopRects?(): ScreenRect[];
  isAnyFocused(): boolean;
}

interface ScreenHandlerPorts {
  leases: Pick<ScreenLeaseManager, "checkpoint" | "abort" | "observe" | "observed">;
  ready?: () => boolean;
  helper: ScreenHelper;
  windows: AtlasWindowState;
  noteSyntheticPointer?: (x: number, y: number) => void;
  newObservationId?: () => string;
  atlasPid?: number;
}

const SETTINGS = "System Settings, Privacy & Security";
const REFUSALS: Record<string, [DeviceRefusalCode, string]> = {
  lease_expired: ["lease_expired", "The foreground screen-control lease is no longer active."],
  user_aborted: ["user_aborted", "The user stopped foreground screen control."],
  atlas_window_blocked: [
    "atlas_window_blocked",
    "That target is an Atlas window: Atlas never clicks or types into its own windows.",
  ],
  secure_input: [
    "secure_input",
    "Secure input is active (a password or sensitive field owns the keyboard); the user must enter it themselves.",
  ],
  elevated_window: [
    "elevated_window",
    "That window runs with elevated administrator rights, so Atlas cannot send input to it.",
  ],
  accessibility_denied: [
    "accessibility_denied",
    `This computer doesn't let Atlas control the screen yet: in ${SETTINGS}, turn on Atlas under Accessibility.`,
  ],
  screen_recording_denied: [
    "screen_recording_denied",
    `This computer doesn't let Atlas see the screen yet: in ${SETTINGS}, turn on Atlas under Screen Recording, then reopen Atlas.`,
  ],
  target_changed: [
    "changed",
    "The app or window there changed since Atlas looked at the screen, so it stopped. Some of the input may already have been sent: look at the screen again before acting.",
  ],
  bad_request: ["bad_request", "That foreground screen request was malformed."],
  unknown_key: ["bad_request", "That isn't a key Atlas can press."],
  capture_failed: ["failed", "The display screenshot couldn't be taken."],
  input_failed: ["failed", "The foreground screen input couldn't be sent."],
  unknown_command: ["failed", "Atlas on this computer doesn't support full-screen control yet."],
  helper_missing: ["failed", "Atlas's helper isn't running on this computer, so nothing was done."],
  helper_exited: [
    "unconfirmed",
    "Atlas's helper stopped before answering: look at the screen again before trying again.",
  ],
  helper_timeout: [
    "unconfirmed",
    "Atlas's helper didn't answer in time: look at the screen again before trying again.",
  ],
  wayland_unsupported: [
    "failed",
    "Full-screen control requires an X11 session on Linux; Wayland does not allow global input automation.",
  ],
  display_unavailable: [
    "failed",
    "No X11 display is available on this computer for full-screen control.",
  ],
  atspi_unavailable: ["failed", "Desktop accessibility (AT-SPI2) is not running on this computer."],
};

function pointInRect(x: number, y: number, rect: ScreenRect): boolean {
  return x >= rect.x && x < rect.x + rect.width && y >= rect.y && y < rect.y + rect.height;
}

function pointInAnyRect(x: number, y: number, rects: readonly ScreenRect[]): boolean {
  return rects.some((rect) => pointInRect(x, y, rect));
}

function mapRefusal(error: string): DeviceRefused {
  const [code, words] = REFUSALS[error] ?? [
    "failed",
    `Foreground screen control failed (${error}).`,
  ];
  return new DeviceRefused(code, words);
}

/** Reads visible, non-border Atlas windows from Electron's `BrowserWindow.getAllWindows()`. */
export function electronAtlasWindows(ownedBorderIds: () => ReadonlySet<number>): AtlasWindowState {
  const ownWindows = () => {
    const borderIds = ownedBorderIds();
    return BrowserWindow.getAllWindows().filter(
      (win) => !win.isDestroyed() && !borderIds.has(win.id),
    );
  };
  const toRect = (win: BrowserWindow): ScreenRect => {
    const dip = win.getBounds();
    if (process.platform === "darwin") return dip;
    try {
      return screen.dipToScreenRect(win, dip);
    } catch {
      return dip;
    }
  };
  const isShown = (win: BrowserWindow): boolean => {
    if (!win.isVisible()) return false;
    // Parked overlays (such as the floating Capsule) stay `isVisible() === true` at opacity 0
    // with click-through enabled; masking or blocking them blacks out apps underneath.
    return typeof win.getOpacity === "function" ? win.getOpacity() > 0.01 : true;
  };
  return {
    visibleRects: () => ownWindows().filter(isShown).map(toRect),
    alwaysOnTopRects: () =>
      ownWindows()
        .filter((win) => isShown(win) && win.isAlwaysOnTop())
        .map(toRect),
    isAnyFocused: () => ownWindows().some((win) => win.isFocused()),
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asRect(value: unknown): ScreenRect | null {
  if (!isRecord(value)) return null;
  if (
    typeof value["x"] === "number" &&
    typeof value["y"] === "number" &&
    typeof value["width"] === "number" &&
    typeof value["height"] === "number" &&
    Number.isFinite(value["x"]) &&
    Number.isFinite(value["y"]) &&
    Number.isFinite(value["width"]) &&
    Number.isFinite(value["height"]) &&
    value["width"] > 0 &&
    value["height"] > 0
  ) {
    return { x: value["x"], y: value["y"], width: value["width"], height: value["height"] };
  }
  return null;
}

function readScreenshot(
  reply: Record<string, unknown>,
  observationId: string,
  excludedRects: ScreenRect[],
): ScreenScreenshotResult {
  const image = isRecord(reply["image"]) ? reply["image"] : null;
  const bounds = asRect(reply["screen_bounds"]);
  if (
    !image ||
    (image["media_type"] !== "image/jpeg" && image["media_type"] !== "image/png") ||
    typeof image["data"] !== "string" ||
    typeof reply["width"] !== "number" ||
    typeof reply["height"] !== "number" ||
    typeof reply["scale"] !== "number" ||
    !Number.isFinite(reply["scale"]) ||
    reply["scale"] <= 0 ||
    !Number.isSafeInteger(reply["width"]) ||
    !Number.isSafeInteger(reply["height"]) ||
    reply["width"] <= 0 ||
    reply["height"] <= 0 ||
    !bounds
  ) {
    throw new DeviceRefused(
      "failed",
      "Atlas's helper answered screen-screenshot in an unknown shape.",
    );
  }
  const masks = reply["excluded_rects"];
  if (masks !== undefined && !Array.isArray(masks)) throw mapRefusal("capture_failed");
  const helperExcluded = masks?.map((value: unknown) => {
    const rect = asRect(value);
    if (!rect) throw mapRefusal("capture_failed");
    return rect;
  });
  return {
    observation_id:
      typeof reply["observation_id"] === "string" && reply["observation_id"]
        ? reply["observation_id"]
        : observationId,
    image: { media_type: image["media_type"], data: image["data"] },
    width: reply["width"],
    height: reply["height"],
    screen_bounds: bounds,
    scale: reply["scale"],
    excluded_rects: helperExcluded ?? excludedRects,
  };
}

function readActed(reply: Record<string, unknown>): ScreenActedResult {
  return { via: reply["via"] === "ax" ? "ax" : "events" };
}

function readHitTest(reply: Record<string, unknown>, atlasPid: number): ScreenHitTestResult {
  const pid = typeof reply["pid"] === "number" ? reply["pid"] : null;
  const isAtlas = reply["is_atlas"] === true || (pid !== null && pid === atlasPid);
  const windowBounds = asRect(reply["window_bounds"]);
  return {
    is_atlas: isAtlas,
    app: typeof reply["app"] === "string" ? reply["app"] : "",
    title: typeof reply["title"] === "string" ? reply["title"] : "",
    description: typeof reply["description"] === "string" ? reply["description"] : "",
    ax_role: typeof reply["role"] === "string" ? reply["role"] : "",
    pid,
    bundle_id: typeof reply["bundle_id"] === "string" ? reply["bundle_id"] : null,
    subrole: typeof reply["subrole"] === "string" ? reply["subrole"] : null,
    window_bounds: windowBounds,
  };
}

export function createScreenControlHandlers(
  ports: ScreenHandlerPorts,
): Pick<DeviceHandlers, ScreenActionMethod> {
  const atlasPid = ports.atlasPid ?? process.pid;
  const nextObservationId = ports.newObservationId ?? (() => randomUUID());

  const checkpoint = (leaseId: string, signal?: AbortSignal) => {
    const check = ports.leases.checkpoint(leaseId);
    if (ports.ready && !ports.ready())
      throw new DeviceRefused("locked", "Waiting for the computer's input monitor.");
    return () => {
      check();
      if (signal?.aborted) throw mapRefusal("user_aborted");
    };
  };

  // Only once it is there: a refused input never moved the pointer, and measuring the user's next
  // movement from where it would have gone looks like a takeover. Until the reply, the helper's own
  // events say where it is.
  const pointed = async (
    check: () => void,
    { x, y }: { x: number; y: number },
    request: HelperRequest,
  ): Promise<ScreenActedResult> => {
    const reply = await callHelper(check, request);
    ports.noteSyntheticPointer?.(x, y);
    return readActed(reply);
  };

  const callHelper = async (
    check: () => void,
    request: HelperRequest,
  ): Promise<Record<string, unknown>> => {
    check();
    const reply = await ports.helper.request(request);
    check();
    if (!reply.ok) {
      if (reply.error === "accessibility_denied" || reply.error === "screen_recording_denied")
        ports.leases.abort("disconnect");
      // The helper refuses everything from here on, so the border and Stop must not stay up.
      if (reply.error === "user_aborted") ports.leases.abort("physical_input");
      throw mapRefusal(reply.error);
    }
    return reply;
  };

  function refuseAtlasPoint(): never {
    throw new DeviceRefused(
      "atlas_window_blocked",
      "That point is inside an Atlas window: Atlas never clicks or interacts with its own windows.",
    );
  }

  const pointHitsKnownTopAtlas = (
    x: number,
    y: number,
    visible: readonly ScreenRect[],
  ): boolean => {
    if (!pointInAnyRect(x, y, visible)) return false;
    const onTop = ports.windows.alwaysOnTopRects?.() ?? [];
    return ports.windows.isAnyFocused() || pointInAnyRect(x, y, onTop);
  };

  const guardPoint = async (check: () => void, x: number, y: number): Promise<void> => {
    const visible = ports.windows.visibleRects();
    if (!pointInAnyRect(x, y, visible)) return;
    if (pointHitsKnownTopAtlas(x, y, visible)) refuseAtlasPoint();
    // Atlas is unfocused and not always-on-top here, so another foreground app may cover Atlas.
    // Confirm the topmost window via live hit-test, failing closed if Atlas or unknown.
    let hit: ScreenHitTestResult | null = null;
    try {
      const reply = await callHelper(check, { cmd: "screen-hit-test", x, y });
      hit = readHitTest(reply, atlasPid);
    } catch (error) {
      if (error instanceof DeviceRefused && error.code !== "failed") throw error;
      refuseAtlasPoint();
    }
    if (hit === null || hit.is_atlas || hit.pid === null) refuseAtlasPoint();
  };

  const guardDispatch = (check: () => void, ...points: { x: number; y: number }[]): void => {
    check();
    const visible = ports.windows.visibleRects();
    for (const point of points)
      if (pointHitsKnownTopAtlas(point.x, point.y, visible)) refuseAtlasPoint();
  };

  const guardKeyboard = (): void => {
    if (ports.windows.isAnyFocused()) {
      throw new DeviceRefused(
        "atlas_window_blocked",
        "An Atlas window is focused: Atlas never sends keyboard input to its own windows.",
      );
    }
  };

  /** Null when no app is in front, which is an answer; not knowing is a refusal. */
  const frontPid = async (check: () => void): Promise<number | null> => {
    check();
    const reply = await ports.helper.request({ cmd: "frontmost" });
    check();
    if (reply.ok && typeof reply["pid"] === "number") return reply["pid"];
    if (!reply.ok && reply.error === "no_frontmost_app") return null;
    throw new DeviceRefused(
      "failed",
      "Atlas couldn't tell which app is in front, so nothing was done. Look at the screen again.",
    );
  };

  /** Input acts only on the newest look. A helper that can compare the screen is told which. */
  const seenIn = (params: { lease_id: string; observation_id: string }) => {
    const seen = ports.leases.observed(params.lease_id, params.observation_id);
    if (!seen) throw mapRefusal("target_changed");
    return { seen, sent: seen.helperChecks ? { observation_id: seen.id } : {} };
  };

  const guardFront = async (check: () => void, seen: ScreenObservation): Promise<void> => {
    if (!seen.helperChecks && (await frontPid(check)) !== seen.frontPid)
      throw mapRefusal("target_changed");
  };

  return {
    "screen.screenshot": async (params, signal) => {
      const check = checkpoint(params.lease_id, signal);
      ports.leases.observe(params.lease_id, null);
      const before = ports.windows.visibleRects();
      const excluded = [...before, ...(params.atlas_rects ?? [])];
      const front = await frontPid(check).catch(() => undefined);
      const reply = await callHelper(check, {
        cmd: "screen-screenshot",
        atlas_rects: excluded,
        atlas_pid: atlasPid,
      });
      // The helper masked the original rectangles. A window may have moved or
      // appeared while the OS was composing the frame. Never publish that image.
      const after = ports.windows.visibleRects();
      if (
        after.length !== before.length ||
        after.some((rect, i) => {
          const old = before[i];
          return (
            !old ||
            old.x !== rect.x ||
            old.y !== rect.y ||
            old.width !== rect.width ||
            old.height !== rect.height
          );
        })
      )
        throw mapRefusal("capture_failed");
      const shown = readScreenshot(reply, nextObservationId(), excluded);
      const id = shown.observation_id;
      const helperChecks = id === reply["observation_id"];
      // The picture is of the app in front both before and after it, or of neither for certain.
      if (!helperChecks && (front === undefined || (await frontPid(check)) !== front))
        throw mapRefusal("capture_failed");
      ports.leases.observe(params.lease_id, { id, helperChecks, frontPid: front ?? null });
      return shown;
    },
    "screen.click": async (params, signal) => {
      const check = checkpoint(params.lease_id, signal);
      const { sent } = seenIn(params);
      await guardPoint(check, params.x, params.y);
      guardDispatch(check, params);
      return pointed(check, params, {
        cmd: "screen-click",
        x: params.x,
        y: params.y,
        button: params.button ?? "left",
        clicks: params.clicks ?? 1,
        ...sent,
      });
    },
    "screen.drag": async (params, signal) => {
      const check = checkpoint(params.lease_id, signal);
      const { sent } = seenIn(params);
      await guardPoint(check, params.start.x, params.start.y);
      await guardPoint(check, params.end.x, params.end.y);
      guardDispatch(check, params.start, params.end);
      return pointed(check, params.end, {
        cmd: "screen-drag",
        from: params.start,
        to: params.end,
        button: params.button ?? "left",
        ...sent,
      });
    },
    "screen.move": async (params, signal) => {
      const check = checkpoint(params.lease_id, signal);
      const { sent } = seenIn(params);
      await guardPoint(check, params.x, params.y);
      guardDispatch(check, params);
      return pointed(check, params, {
        cmd: "screen-move",
        x: params.x,
        y: params.y,
        ...sent,
      });
    },
    "screen.scroll": async (params, signal) => {
      const check = checkpoint(params.lease_id, signal);
      const { sent } = seenIn(params);
      await guardPoint(check, params.x, params.y);
      guardDispatch(check, params);
      return pointed(check, params, {
        cmd: "screen-scroll",
        x: params.x,
        y: params.y,
        direction: params.direction,
        amount: params.amount ?? 3,
        ...sent,
      });
    },
    "screen.key": async (params, signal) => {
      const check = checkpoint(params.lease_id, signal);
      const { seen, sent } = seenIn(params);
      guardKeyboard();
      await guardFront(check, seen);
      guardKeyboard();
      const reply = await callHelper(check, { cmd: "screen-key", key: params.key, ...sent });
      return readActed(reply);
    },
    "screen.type": async (params, signal) => {
      const check = checkpoint(params.lease_id, signal);
      const { seen, sent } = seenIn(params);
      guardKeyboard();
      await guardFront(check, seen);
      guardKeyboard();
      const reply = await callHelper(check, { cmd: "screen-type", text: params.text, ...sent });
      return readActed(reply);
    },
    "screen.hit_test": async (params, signal) => {
      const check = checkpoint(params.lease_id, signal);
      const visible = ports.windows.visibleRects();
      if (pointHitsKnownTopAtlas(params.x, params.y, visible)) refuseAtlasPoint();
      const reply = await callHelper(check, { cmd: "screen-hit-test", x: params.x, y: params.y });
      const hit = readHitTest(reply, atlasPid);
      if (hit.is_atlas || (pointInAnyRect(params.x, params.y, visible) && hit.pid === null)) {
        throw new DeviceRefused(
          "atlas_window_blocked",
          "That target belongs to Atlas itself: Atlas never interacts with its own windows.",
        );
      }
      return hit;
    },
  };
}
