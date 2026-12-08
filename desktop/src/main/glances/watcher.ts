// The Glance watcher (a Mac or a PC): while the Glances switch is on, the helper reports the user's
// moves, and a short pause after the last reads the front window's text; a read on the never-read
// list, of Atlas's own windows, of an unconnected account or adding nothing is dropped.
import {
  type Glance,
  LONGEST_GLANCE_APP,
  LONGEST_GLANCE_BUNDLE_ID,
  LONGEST_GLANCE_TITLE,
  LONGEST_GLANCE_URL,
  MOST_TEXT_CHARS,
} from "../../contract/generated";
import type { HelperRequest } from "../helper/client";
import type { FocusEvent, HelperReply } from "../helper/protocol";
import { type ConnectedAccounts, isUnconnectedAccount } from "./app-accounts";
import { type GlanceBlocklist, isNeverRead, mergedNeverRead } from "./never-read";
import { KeptPages, type PageRead } from "./near-copies";
import type { GlanceOutbox } from "./outbox";
import type { GlanceTally } from "./tally";

const GLANCE_PLATFORMS: ReadonlySet<string> = new Set(["darwin", "win32"]);

/** How long the user's moves pause before the window is read. */
export const PAUSE_MS = 2_000;
export const ACCESS_EVERY_MS = 5_000;

/** A sign the user moved on: a focus event, or a click (from `keys`). */
export type MoveEvent = FocusEvent | { event: "click" };

/** The helper's refusals of a window on the never-read list (native/contract.md, `window-text`). */
const NEVER_READ_REFUSALS: ReadonlySet<string> = new Set([
  "secure_input",
  "blocked_app",
  "blocked_host",
  "unknown_page",
  "private_window",
]);

export interface GlanceWatcherOptions {
  helper: { request(request: HelperRequest): Promise<HelperReply> };
  accessibility(): Promise<boolean>;
  outbox: Pick<GlanceOutbox, "put">;
  tally: GlanceTally;
  /** Atlas's own process, whose windows are never read. */
  ownPid: number;
  now(): number;
  newId(): string;
  platform: string;
  /** Whether a Compose or Dictate press is under way: it asks the helper too, and a read would
   * hold it up, so the read waits until the press is done. */
  pressing(): boolean;
  accounts(): ConnectedAccounts;
  /** User-added apps and hosts Glances should never read. */
  blocked?: () => Partial<GlanceBlocklist>;
}

/** Off: the switch is off. Waiting: on, but Accessibility isn't granted (or the helper couldn't
 * start watching). Watching: reading as the user moves. */
type Phase = "off" | "waiting" | "watching";

interface WindowText extends PageRead {
  pid: number;
  bundleId?: string;
}

export class GlanceWatcher {
  private phase: Phase = "off";
  private generation = 0;
  private accessChecks: ReturnType<typeof setInterval> | undefined;
  private pause: ReturnType<typeof setTimeout> | undefined;
  private resumeTimer: ReturnType<typeof setTimeout> | undefined;
  private pausedUntilMs: number | null = null;
  private reading = false;
  private readAgain = false;
  private readonly pages = new KeptPages();

  constructor(private readonly options: GlanceWatcherOptions) {}

  /** Temporarily pause Glances until `epochMs` (or pass null to resume immediately). */
  pauseUntil(epochMs: number | null): void {
    clearTimeout(this.resumeTimer);
    this.resumeTimer = undefined;
    const now = this.options.now();
    if (epochMs !== null && epochMs > now) {
      this.pausedUntilMs = epochMs;
      clearTimeout(this.pause);
      const wait = Math.min(epochMs - now, 2_147_483_647);
      this.resumeTimer = setTimeout(() => {
        this.pausedUntilMs = null;
        this.resumeTimer = undefined;
        if (this.phase === "watching") this.moved({ event: "click" });
      }, wait);
      return;
    }
    this.pausedUntilMs = null;
    if (this.phase === "watching") this.moved({ event: "click" });
  }

  private isPaused(): boolean {
    if (this.pausedUntilMs === null) return false;
    if (this.options.now() >= this.pausedUntilMs) {
      this.pausedUntilMs = null;
      return false;
    }
    return true;
  }

  switched(on: boolean): void {
    if (!GLANCE_PLATFORMS.has(this.options.platform)) return;
    if (!on) {
      clearInterval(this.accessChecks);
      clearTimeout(this.resumeTimer);
      this.resumeTimer = undefined;
      this.stopWatching("off");
      this.phase = "off";
      return;
    }
    if (this.phase !== "off") return;
    this.phase = "waiting";
    this.accessChecks = setInterval(() => void this.checkAccess(), ACCESS_EVERY_MS);
    void this.checkAccess();
  }

  /** The user moved on: the window is read once their moves pause; moving to Atlas reads none. */
  moved(event: MoveEvent): void {
    if (this.phase !== "watching" || this.isPaused()) return;
    clearTimeout(this.pause);
    if ("pid" in event && event.pid === this.options.ownPid) return;
    this.pause = setTimeout(() => void this.read(), PAUSE_MS);
  }

  private async checkAccess(): Promise<void> {
    const granted = await this.options.accessibility().catch(() => false);
    if (granted && this.phase === "waiting") await this.startWatching();
    else if (!granted && this.phase === "watching") this.stopWatching("waiting");
  }

  private async startWatching(): Promise<void> {
    this.phase = "watching";
    const generation = ++this.generation;
    const reply = await this.options.helper.request({ cmd: "watch-focus", on: true });
    if (generation !== this.generation) return;
    if (!reply.ok) {
      this.generation += 1;
      this.phase = "waiting";
      return;
    }
    this.moved({ event: "click" });
  }

  private stopWatching(next: Exclude<Phase, "watching">): void {
    if (this.phase !== "watching") return;
    this.generation += 1;
    this.phase = next;
    clearTimeout(this.pause);
    void this.options.helper.request({ cmd: "watch-focus", on: false });
  }

  /** One read at a time; moves while one is under way read again once it is done. */
  private async read(): Promise<void> {
    if (this.isPaused()) return;
    if (this.options.pressing()) {
      this.moved({ event: "click" });
      return;
    }
    if (this.reading) {
      this.readAgain = true;
      return;
    }
    this.reading = true;
    const generation = this.generation;
    const extraBlocked = this.options.blocked?.();
    try {
      const reply = await this.options.helper.request({
        cmd: "window-text",
        blocked: mergedNeverRead(extraBlocked),
      });
      if (generation === this.generation && !this.isPaused())
        await this.consider(reply, extraBlocked);
    } catch (error) {
      console.warn(`[glances] a Glance wasn't kept: ${String(error)}`);
    } finally {
      this.reading = false;
      if (this.readAgain) {
        this.readAgain = false;
        this.moved({ event: "click" });
      }
    }
  }

  private async consider(
    reply: HelperReply,
    extraBlocked?: Partial<GlanceBlocklist>,
  ): Promise<void> {
    const { tally } = this.options;
    if (!reply.ok) {
      if (NEVER_READ_REFUSALS.has(reply.error)) tally.neverRead += 1;
      else if (reply.error === "accessibility_denied") this.stopWatching("waiting");
      return;
    }
    const read = windowTextOf(reply);
    if (!read) return;
    if (read.pid === this.options.ownPid || isNeverRead(read, extraBlocked)) {
      tally.neverRead += 1;
      return;
    }
    if (isUnconnectedAccount(read, this.options.accounts())) {
      tally.notConnected += 1;
      return;
    }
    const now = this.options.now();
    if (!this.pages.adds(read, now)) {
      tally.nearCopies += 1;
      return;
    }
    await this.options.outbox.put(glanceOf(read, this.options.newId(), now));
  }
}

function windowTextOf(reply: HelperReply & { ok: true }): WindowText | null {
  const { app, pid, text, bundle_id: bundleId, title, url } = reply;
  if (typeof app !== "string" || typeof pid !== "number" || typeof text !== "string") return null;
  return {
    app,
    pid,
    text,
    ...(typeof bundleId === "string" ? { bundleId } : {}),
    ...(typeof title === "string" ? { title } : {}),
    ...(typeof url === "string" ? { url } : {}),
  };
}

function glanceOf(read: WindowText, id: string, now: number): Glance {
  return {
    id,
    taken_at: now / 1000,
    app: cut(read.app, LONGEST_GLANCE_APP),
    bundle_id: cut(read.bundleId ?? "", LONGEST_GLANCE_BUNDLE_ID),
    title: cut(read.title ?? "", LONGEST_GLANCE_TITLE),
    url: read.url && read.url.length <= LONGEST_GLANCE_URL ? read.url : null,
    text: cut(read.text, MOST_TEXT_CHARS),
  };
}

// Never ending on half a character: a lone surrogate is something the engine can't keep.
function cut(text: string, most: number): string {
  if (text.length <= most) return text;
  const last = text.charCodeAt(most - 1);
  return text.slice(0, last >= 0xd800 && last <= 0xdbff ? most - 1 : most);
}
