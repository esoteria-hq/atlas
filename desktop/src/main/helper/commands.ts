// The helper's commands as Dictate, Compose and onboarding use them, typed over the client.
import { composeBlocked, onlyTheName } from "../compose/never-look";
import { type KeyChoices, helperChord } from "../../shared/keys";
import { isFiniteNumber, isRecord } from "../../shared/narrow";
import type { Capture, ComposeHelper } from "../compose/controller";
import type { InsertResult } from "../dictate/take";
import type { Front } from "../listening";
import type { HelperClient, HelperRequest } from "./client";
import type { HelperReply } from "./protocol";

/** The permissions the helper can show macOS's prompt for. */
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
  /** Each app's Automation, by bundle id, for the apps the read named. */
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
/** A round trip this short pins the helper's clock to within half of it: measuring stops. */
const CLOCK_TRIP_GOOD_MS = 2;
/** Rounds of CLOCK_TRIPS, a second apart, until one is that short: a busy first second at launch
 * (main's queue holding the replies) or a helper not yet answering costs no more than that. */
const CLOCK_ROUNDS = 10;
const CLOCK_ROUND_WAIT_MS = 1_000;
const KEY_TIME_KEPT_MS = 2_000;

/** Windows' helper speaks physical pixels; these turn them into Electron's points
 * (`screen.screenToDipPoint`, `screenToDipRect`). */
export interface PixelPoints {
  point(point: { x: number; y: number }): { x: number; y: number };
  rect(rect: { x: number; y: number; width: number; height: number }): {
    x: number;
    y: number;
    width: number;
    height: number;
  };
}

/** The helper commands Dictate and Compose use, as their controllers want them. */
export class Helper implements ComposeHelper {
  private readonly screenRecordingListeners = new Set<(read: ScreenRecordingObservation) => void>();

  /** Permission observations from calls already made for a press, owned by this helper. */
  onScreenRecording(listener: (read: ScreenRecordingObservation) => void): () => void {
    this.screenRecordingListeners.add(listener);
    return () => {
      this.screenRecordingListeners.delete(listener);
    };
  }

  private screenRecording(read: ScreenRecordingObservation): void {
    for (const listener of this.screenRecordingListeners) listener(read);
  }

  /** Main's clock less the helper's, in ms, by the shortest round trip `syncClock` has seen; the
   * offset may be off by half that trip either way. */
  private clock: { offsetMs: number; tripMs: number } | null = null;

  /** `points` where the helper speaks pixels (Windows); a Mac's speaks points already. `now` is
   * main's clock, `performance.now`. */
  constructor(
    private readonly client: HelperClient,
    readonly points: PixelPoints | null = null,
    private readonly now: () => number = () => performance.now(),
  ) {}

  /** Measures how far the helper's clock is from main's by `clock` round trips, the shortest
   * kept, as its middle is nearest the moment the helper read; in rounds until one is short
   * (CLOCK_ROUNDS). The two are one clock on a Mac and on Windows (native/contract.md), so a
   * measure holds while Atlas runs. */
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

  /** Arms the tap on the rep's chords: Compose's, and Dictate's in place of fn when chosen; with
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

  /** One command as it is, for Apps' app-* commands (`mac-apps/apps.ts`). */
  request(request: HelperRequest): Promise<HelperReply> {
    return this.client.request(request);
  }

  suspendKeys(on: boolean): Promise<HelperReply> {
    return this.client.request({ cmd: "keys-suspend", on });
  }

  audioInputs(): Promise<HelperReply> {
    return this.client.request({ cmd: "audio-inputs" });
  }

  /** Whether the tap hears the keys now: armed, and the helper not restarting. */
  get keysArmed(): boolean {
    return this.client.keysArmed;
  }

  /** Fails open: a broken probe must not stop dictation (old Atlas secure-input.ts). */
  async secureInputOn(): Promise<boolean> {
    const reply = await this.client.request({ cmd: "secure-input" });
    if (reply.ok && typeof reply["screen_recording"] === "boolean")
      this.screenRecording({ allowed: reply["screen_recording"], source: "preflight" });
    return reply.ok && reply["enabled"] === true;
  }

  /** The front app, and where its window is (in Electron's points) when the helper can say. */
  async frontmost(): Promise<Front> {
    const reply = await this.client.request({ cmd: "frontmost" });
    if (!reply.ok || typeof reply["app"] !== "string") return { app: null };
    const window = reply["window_bounds"];
    if (!isBounds(window)) return { app: reply["app"] };
    return { app: reply["app"], window: this.points ? this.points.rect(window) : window };
  }

  /** An accessibility announcement, which VoiceOver says while focus stays in the user's app (a
   * Mac's alone: main/announcer.ts); nothing waits on it. */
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

  /** Asks macOS to make the running app `pid` the active app (a Mac only); whether the helper
   * took the request. */
  async activate(pid: number): Promise<boolean> {
    return (await this.client.request({ cmd: "activate", pid })).ok;
  }

  async insertText({ text, target }: { text: string; target?: string }): Promise<InsertResult> {
    const reply = await this.client.request({
      cmd: "insert-text",
      text,
      ...(target ? { target } : {}),
    });
    if (reply.ok) return "typed";
    if (
      reply.error === "no_focused_field" ||
      reply.error === "accessibility_denied" ||
      reply.error === "elevated_window" ||
      reply.error === "target_changed"
    ) {
      return reply.error;
    }
    return "not_insertable";
  }

  async paste(target?: string): Promise<boolean> {
    return (await this.client.request({ cmd: "paste", ...(target ? { target } : {}) })).ok;
  }

  /** What is in front for a Compose press, never the picture or highlight of a window it never
   * looks at (never-look.ts), and of such a window only the app's name; a capture that fails knows
   * nothing. */
  async captureScreen(expectedApp?: string | null): Promise<Capture> {
    const blocked = composeBlocked();
    const reply = await this.client.request({
      cmd: "capture",
      blocked,
      ...(expectedApp ? { expected_app: expectedApp } : {}),
    });
    if (!reply.ok) return {};
    const capture: Capture = {};
    for (const field of ["app", "title", "url", "selection", "target"] as const) {
      const value = reply[field];
      if (typeof value === "string" && value) capture[field] = value;
    }
    const bundleId = reply["bundle_id"];
    if (typeof bundleId === "string" && bundleId) capture.bundleId = bundleId;
    const selectionTarget = reply["selection_target"];
    if (typeof selectionTarget === "string" && selectionTarget)
      capture.selectionTarget = selectionTarget;
    const image = reply["image"];
    if (isPicture(image)) {
      capture.image = image;
      const bounds = reply["bounds"];
      if (isBounds(bounds)) capture.bounds = this.points ? this.points.rect(bounds) : bounds;
    }
    if (typeof reply["no_image"] === "string") capture.noImage = reply["no_image"];
    // Only the app's name of a window a press never looks at, whatever the helper sent (P-R203).
    const kept = onlyTheName(capture);
    if (kept.noImage === "screen_recording_denied")
      this.screenRecording({ allowed: false, source: "capture" });
    else if (kept.image) this.screenRecording({ allowed: true, source: "capture" });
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

  /** Ends this helper and starts a new one, which takes in the switches turned on since this one
   * started: Input Monitoring and Screen Recording only reach a process started after them. */
  restart(): void {
    this.client.restart();
  }
}

/** The grants in a `permissions` reply, or in the line `atlas-helper permissions-now` prints. */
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

function isBounds(value: unknown): value is NonNullable<Capture["bounds"]> {
  return (
    isRecord(value) &&
    ["x", "y", "width", "height"].every((side) => typeof value[side] === "number")
  );
}

function isPicture(value: unknown): value is NonNullable<Capture["image"]> {
  return (
    isRecord(value) &&
    (value["media_type"] === "image/jpeg" || value["media_type"] === "image/png") &&
    typeof value["data"] === "string"
  );
}
