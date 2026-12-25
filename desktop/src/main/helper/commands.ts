// The helper's commands as Dictate, Compose and onboarding use them, typed over the client.
import { composeBlocked, neverLookMatch, onlyTheName } from "../compose/never-look";
import { type KeyChoices, helperChord } from "../../shared/keys";
import { isFiniteNumber, isRecord } from "../../shared/narrow";
import type { ComposePicture, ComposeWindow } from "../../contract/generated";
import type { Bounds, Capture, ComposeHelper } from "../compose/controller";
import type { InsertResult, PasteResult } from "../dictate/take";
import type { Front } from "../listening";
import type { HelperClient, HelperRequest } from "./client";
import type { HelperReply } from "./protocol";

export type GrantName = "accessibility" | "input_monitoring" | "screen_recording" | "meeting_audio";
/** What macOS says of one app's Automation, or of meeting audio; `not_running` and `unknown` are
 * answers macOS couldn't give. */
export type HelperAccess = "granted" | "denied" | "not_asked" | "not_running" | "unknown";
export interface Grants {
  accessibility: boolean;
  input_monitoring: boolean;
  screen_recording: boolean;
  /** Absent from a Windows helper, and from a Mac helper older than this field. */
  meeting_audio: HelperAccess;
  automation: Record<string, HelperAccess>;
}

export interface ScreenRecordingObservation {
  allowed: boolean;
  source: "preflight" | "capture";
}

const ACCESS: readonly HelperAccess[] = [
  "granted",
  "denied",
  "not_asked",
  "not_running",
  "unknown",
];
const isAccess = (value: unknown): value is HelperAccess => ACCESS.some((known) => known === value);

const CLOCK_TRIPS = 3;
const CLOCK_TRIP_GOOD_MS = 2;
const CLOCK_ROUNDS = 10;
const CLOCK_ROUND_WAIT_MS = 1_000;
const KEY_TIME_KEPT_MS = 2_000;

/**
 * Turns the Windows helper's physical pixels into Electron's points (`screen.screenToDipPoint`).
 */
export interface PixelPoints {
  point(point: { x: number; y: number }): { x: number; y: number };
  rect(rect: { x: number; y: number; width: number; height: number }): {
    x: number;
    y: number;
    width: number;
    height: number;
  };
}

export class Helper implements ComposeHelper {
  private readonly screenRecordingListeners = new Set<(read: ScreenRecordingObservation) => void>();
  private readonly accessibilityDeniedListeners = new Set<() => void>();

  onScreenRecording(listener: (read: ScreenRecordingObservation) => void): () => void {
    this.screenRecordingListeners.add(listener);
    return () => {
      this.screenRecordingListeners.delete(listener);
    };
  }

  onAccessibilityDenied(listener: () => void): () => void {
    this.accessibilityDeniedListeners.add(listener);
    return () => {
      this.accessibilityDeniedListeners.delete(listener);
    };
  }

  private screenRecording(read: ScreenRecordingObservation): void {
    for (const listener of this.screenRecordingListeners) listener(read);
  }

  private accessibilityDenied(): void {
    for (const listener of this.accessibilityDeniedListeners) listener();
  }

  private clock: { offsetMs: number; tripMs: number } | null = null;

  /**
   * `points` where the helper speaks pixels (Windows); `now` is main's clock, `performance.now`.
   */
  constructor(
    private readonly client: HelperClient,
    readonly points: PixelPoints | null = null,
    private readonly now: () => number = () => performance.now(),
  ) {}

  /** Measures the helper's clock against main's by `clock` round trips, keeping the shortest; one
   * clock on a Mac and on Windows (native/contract.md), so a measure holds while Atlas runs. */
  async syncClock(): Promise<void> {
    for (let round = 0; round < CLOCK_ROUNDS; round += 1) {
      if (round > 0) await new Promise((resolve) => setTimeout(resolve, CLOCK_ROUND_WAIT_MS));
      await this.clockRound();
      if (this.clock && this.clock.tripMs <= CLOCK_TRIP_GOOD_MS) return;
    }
  }

  private async clockRound(): Promise<void> {
    for (let trip = 0; trip < CLOCK_TRIPS; trip += 1) {
      const sent = this.now();
      const reply = await this.client.request({ cmd: "clock" });
      const back = this.now();
      if (!reply.ok || !isFiniteNumber(reply["now_ns"])) return;
      const tripMs = back - sent;
      if (!this.clock || tripMs < this.clock.tripMs) {
        this.clock = { offsetMs: (sent + back) / 2 - reply["now_ns"] / 1e6, tripMs };
      }
    }
  }

  /** A key's `atNs` on main's clock, never after now: undefined before the clock is measured, or
   * when the time lands further ahead than the measure's own error allows, or more than
   * KEY_TIME_KEPT_MS ago, which no key just heard can. */
  keyTime(atNs: number): number | undefined {
    if (!this.clock) return undefined;
    const at = atNs / 1e6 + this.clock.offsetMs;
    const now = this.now();
    if (at > now + 1 + this.clock.tripMs / 2 || at < now - KEY_TIME_KEPT_MS) return undefined;
    return Math.min(at, now);
  }

  /** Arms the tap on the user's chords: Compose's, and Dictate's in place of fn when chosen; with
   * none, on the helper's own keys. */
  armKeys(keys?: KeyChoices): Promise<HelperReply> {
    if (!keys) return this.client.request({ cmd: "keys" });
    return this.client.request({
      cmd: "keys",
      compose: helperChord({ chord: keys.compose, platform: process.platform }),
      dictate:
        keys.dictate === "fn"
          ? "fn"
          : helperChord({ chord: keys.dictate, platform: process.platform }),
    });
  }

  request(request: HelperRequest): Promise<HelperReply> {
    const pending = this.client.request(request);
    if (!request.cmd.startsWith("app-")) return pending;
    // Apps use raw commands. Refresh the same status as typing, leaving the refusal intact.
    return pending.then((reply) => {
      if (!reply.ok && reply.error === "accessibility_denied") this.accessibilityDenied();
      return reply;
    });
  }

  suspendKeys(on: boolean): Promise<HelperReply> {
    return this.client.request({ cmd: "keys-suspend", on });
  }

  audioInputs(): Promise<HelperReply> {
    return this.client.request({ cmd: "audio-inputs" });
  }

  get keysArmed(): boolean {
    return this.client.keysArmed;
  }

  /** Mac writing requires an explicit all-clear. Other platforms may lack a helper. */
  async secureInputOn(requireAnswer = false): Promise<boolean | null> {
    const reply = await this.client.request({ cmd: "secure-input" });
    if (reply.ok && typeof reply["screen_recording"] === "boolean")
      this.screenRecording({ allowed: reply["screen_recording"], source: "preflight" });
    if (requireAnswer && (!reply.ok || typeof reply["enabled"] !== "boolean")) return null;
    return reply.ok && reply["enabled"] === true;
  }

  /** The front app, and its window in Electron's points when the helper can say. */
  async frontmost(): Promise<Front> {
    const reply = await this.client.request({ cmd: "frontmost" });
    if (!reply.ok || typeof reply["app"] !== "string") return { app: null };
    const window = reply["window_bounds"];
    if (!isBounds(window)) return { app: reply["app"] };
    return { app: reply["app"], window: this.points ? this.points.rect(window) : window };
  }

  /**
   * An accessibility announcement VoiceOver says while focus stays in the user's app (a Mac's
   * alone).
   */
  announce(words: string): void {
    void this.client.request({ cmd: "announce", text: words, priority: "high" });
  }

  /** Whether a screen reader runs (Windows alone: main/announcer.ts); no when the helper can't
   * say. */
  async screenReader(): Promise<boolean> {
    const reply = await this.client.request({ cmd: "screen-reader" });
    return reply.ok && reply["on"] === true;
  }

  /** The front app's process id; null when the helper can't tell. */
  async frontmostPid(): Promise<number | null> {
    const reply = await this.client.request({ cmd: "frontmost" });
    return reply.ok && typeof reply["pid"] === "number" ? reply["pid"] : null;
  }

  /** Asks macOS to make app `pid` active (a Mac only); whether the helper took the request. */
  async activate(pid: number): Promise<boolean> {
    return (await this.client.request({ cmd: "activate", pid })).ok;
  }

  /** An opaque field reference only. No screen or text travels back with it. */
  async captureWriting(): Promise<
    | {
        target: string;
        app: string;
        bundle: string;
        selection: boolean;
      }
    | "selection"
    | null
  > {
    const reply = await this.client.request({ cmd: "capture-writing", blocked: composeBlocked() });
    if (!reply.ok) {
      if (reply.error === "selection_unsupported") return "selection";
      if (reply.error === "accessibility_denied") this.accessibilityDenied();
      return null;
    }
    const { app, bundle_id: bundle, target, has_selection: selection } = reply;
    if (
      typeof app !== "string" ||
      !app.trim() ||
      typeof bundle !== "string" ||
      !bundle.trim() ||
      typeof target !== "string" ||
      !target.trim() ||
      typeof selection !== "boolean" ||
      reply["no_image"] !== undefined ||
      neverLookMatch({ app, bundleId: bundle })
    )
      return null;
    return { app, bundle, target, selection };
  }

  async writeText(
    target: string,
    text: string,
  ): Promise<
    | { kind: "written"; receipt: string }
    | { kind: "changed" | "unavailable" | "uncertain" | "dropped" }
  > {
    const reply = await this.client.request({
      cmd: "write-text",
      target,
      text,
      blocked: composeBlocked(),
    });
    if (reply.ok) {
      const receipt = reply["receipt"];
      if (typeof receipt === "string" && receipt.trim()) return { kind: "written", receipt };
    } else {
      if (reply.error === "target_changed") return { kind: "changed" };
      if (reply.error === "not_applied") return { kind: "dropped" };
      if (reply.error === "accessibility_denied") this.accessibilityDenied();
      if (
        [
          "accessibility_denied",
          "not_insertable",
          "unknown_command",
          "helper_missing",
          "bad_request",
        ].includes(reply.error)
      )
        return { kind: "unavailable" };
    }
    // A lost reply may follow a successful edit. It must never trigger a second write.
    return { kind: "uncertain" };
  }

  async sameField(target: string): Promise<boolean> {
    return (await this.client.request({ cmd: "check-writing", target, blocked: composeBlocked() }))
      .ok;
  }

  async undoWriting(receipt: string): Promise<"restored" | "changed" | "uncertain"> {
    const reply = await this.client.request({
      cmd: "undo-writing",
      receipt,
      blocked: composeBlocked(),
    });
    if (reply.ok && reply["restored"] === true) return "restored";
    if (!reply.ok && reply.error === "target_changed") return "changed";
    return "uncertain";
  }

  async insertText({ text, target }: { text: string; target?: string }): Promise<InsertResult> {
    const reply = await this.client.request({
      cmd: "insert-text",
      text,
      ...(target ? { target } : {}),
    });
    if (reply.ok) return "typed";
    if (reply.error === "accessibility_denied") {
      this.accessibilityDenied();
      return reply.error;
    }
    if (
      reply.error === "no_focused_field" ||
      reply.error === "elevated_window" ||
      reply.error === "target_changed"
    ) {
      return reply.error;
    }
    return "not_insertable";
  }

  async paste(target?: string): Promise<PasteResult> {
    const reply = await this.client.request({ cmd: "paste", ...(target ? { target } : {}) });
    if (reply.ok) return "pasted";
    if (reply.error === "accessibility_denied") {
      this.accessibilityDenied();
      return reply.error;
    }
    if (reply.error === "elevated_window" || reply.error === "target_changed") {
      return reply.error;
    }
    return "failed";
  }

  /** What is in front for a Compose press; of a window it never looks at (never-look.ts), only the
   * app's name; a capture that fails knows nothing. */
  async captureScreen(expectedApp?: string | null): Promise<Capture> {
    const blocked = composeBlocked();
    const reply = await this.client.request({
      cmd: "capture",
      blocked,
      ...(expectedApp ? { expected_app: expectedApp } : {}),
    });
    if (!reply.ok) return {};
    const capture: Capture = {};
    if (typeof reply["app"] === "string" && reply["app"]) capture.app = reply["app"];
    const bundleId = reply["bundle_id"];
    if (typeof bundleId === "string" && bundleId) capture.bundleId = bundleId;
    const page: NonNullable<Capture["page"]> = {};
    for (const field of ["title", "url", "selection"] as const) {
      const value = reply[field];
      if (typeof value === "string" && value) page[field] = value;
    }
    if (Object.keys(page).length > 0) capture.page = page;
    const targets: NonNullable<Capture["targets"]> = {};
    if (typeof reply["target"] === "string" && reply["target"]) targets.insert = reply["target"];
    const selectionTarget = reply["selection_target"];
    if (typeof selectionTarget === "string" && selectionTarget) targets.selection = selectionTarget;
    if (Object.keys(targets).length > 0) capture.targets = targets;
    if (typeof reply["no_image"] === "string") {
      capture.picture = { kind: "none", reason: reply["no_image"] };
    } else {
      const image = reply["image"];
      if (isPicture(image)) {
        const bounds = reply["bounds"];
        const frontWindow = capturedWindow(reply);
        capture.picture = {
          kind: "image",
          image: { media_type: image.media_type, data: image.data },
          ...(frontWindow && { frontWindow }),
          ...(isBounds(bounds) && { bounds: this.points ? this.points.rect(bounds) : bounds }),
        };
      }
    }
    const kept = onlyTheName(capture);
    if (kept.picture?.kind === "none" && kept.picture.reason === "screen_recording_denied")
      this.screenRecording({ allowed: false, source: "capture" });
    else if (kept.picture?.kind === "image")
      this.screenRecording({ allowed: true, source: "capture" });
    return kept;
  }

  async captureSelection(target: string): Promise<string | undefined> {
    const reply = await this.client.request({ cmd: "capture-selection", target });
    return reply.ok && typeof reply["selection"] === "string" ? reply["selection"] : undefined;
  }

  /** Every grant; `request` shows that prompt first; `automationOf` names apps (bundle ids) whose
   * Automation to read too, never asking (a Mac only). */
  async grants(request?: GrantName, automationOf: readonly string[] = []): Promise<Grants | null> {
    const reply = await this.client.request({
      cmd: "permissions",
      ...(request ? { request } : {}),
      ...(automationOf.length ? { automation: [...automationOf] } : {}),
    });
    return reply.ok ? grantsFrom(reply) : null;
  }

  /**
   * Starts a new helper: Input Monitoring and Screen Recording only reach a process started after
   * them.
   */
  restart(): void {
    this.client.restart();
  }
}

export function grantsFrom(reply: Record<string, unknown>): Grants {
  const automation: Record<string, HelperAccess> = {};
  const said = reply["automation"];
  if (isRecord(said)) {
    for (const [app, access] of Object.entries(said))
      if (isAccess(access)) automation[app] = access;
  }
  const meetingAudio = reply["meeting_audio"];
  return {
    accessibility: reply["accessibility"] === true,
    input_monitoring: reply["input_monitoring"] === true,
    screen_recording: reply["screen_recording"] === true,
    meeting_audio: isAccess(meetingAudio) ? meetingAudio : "unknown",
    automation,
  };
}

function isBounds(value: unknown): value is Bounds {
  return (
    isRecord(value) &&
    ["x", "y", "width", "height"].every((side) => typeof value[side] === "number")
  );
}

/** A partial or incompatible native identity must leave an otherwise usable picture alone. */
function capturedWindow(reply: Record<string, unknown>): ComposeWindow | undefined {
  const { pid, window_id: windowId, bundle_id: bundleId } = reply;
  if (
    !isFiniteNumber(pid) ||
    !Number.isInteger(pid) ||
    pid <= 0 ||
    pid > 2_147_483_647 ||
    !isFiniteNumber(windowId) ||
    !Number.isInteger(windowId) ||
    windowId <= 0 ||
    windowId > 4_294_967_295 ||
    typeof bundleId !== "string" ||
    !/^[A-Za-z0-9.-]{1,256}$/.test(bundleId)
  )
    return undefined;
  return { pid, window_id: windowId, bundle_id: bundleId };
}

function isPicture(value: unknown): value is ComposePicture {
  return (
    isRecord(value) &&
    (value["media_type"] === "image/jpeg" || value["media_type"] === "image/png") &&
    typeof value["data"] === "string" &&
    value["data"].trim().length > 0
  );
}
