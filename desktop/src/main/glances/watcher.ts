// The Glance watcher (a Mac or a PC): while this Device's Glances switch is on and the computer
// lets Atlas use Accessibility (Windows asks for none), it has the helper report the user's moves
// (`watch-focus`), and a short pause after the last move (another app, window or tab, or a click)
// reads the front window's text (`window-text`). A read of a window on the never-read list (never-read.ts), of Atlas's own
// windows, of an app's site or a mail app for an account the user didn't connect
// (app-accounts.ts), or adding nothing to its page's last kept read (near-copies.ts) is
// dropped; the rest go to the outbox as Glances. The switch going off or Accessibility going stops it at once, a read
// under way included. A Compose or Dictate press holds a read back until it is done, since the
// helper answers one request at a time.
import type { Glance } from "../../contract/generated";
import type { HelperRequest } from "../helper/client";
import type { FocusEvent, HelperReply } from "../helper/protocol";
import { type ConnectedAccounts, isUnconnectedAccount } from "./app-accounts";
import { GLANCE_NEVER_READ, isNeverRead } from "./never-read";
import { KeptPages, type PageRead } from "./near-copies";
import type { GlanceOutbox } from "./outbox";
import type { GlanceTally } from "./tally";

/** The computers whose helper reads windows and follows focus: a Mac and a PC. */
const GLANCE_PLATFORMS: ReadonlySet<string> = new Set(["darwin", "win32"]);

/** How long the user's moves pause before the window is read. */
export const PAUSE_MS = 2_000;
/** How often Accessibility is checked while the switch is on. */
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
  /** Whether macOS lets Atlas use Accessibility now. */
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
  /** The user's accounts on each app they connected, as the engine last listed them. */
  accounts(): ConnectedAccounts;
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
  /** Bumped each time watching starts or stops, so a reply from before is let go. */
  private generation = 0;
  private accessChecks: ReturnType<typeof setInterval> | undefined;
  private pause: ReturnType<typeof setTimeout> | undefined;
  private reading = false;
  private readAgain = false;
  private readonly pages = new KeptPages();

  constructor(private readonly options: GlanceWatcherOptions) {}

  /** This Device's Glances switch, as it is now. */
  switched(on: boolean): void {
    if (!GLANCE_PLATFORMS.has(this.options.platform)) return;
    if (!on) {
      clearInterval(this.accessChecks);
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
    if (this.phase !== "watching") return;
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
    // What is in front now is the first page the user is on.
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
    try {
      const reply = await this.options.helper.request({
        cmd: "window-text",
        blocked: GLANCE_NEVER_READ,
      });
      if (generation === this.generation) await this.consider(reply);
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

  private async consider(reply: HelperReply): Promise<void> {
    const { tally } = this.options;
    if (!reply.ok) {
      if (NEVER_READ_REFUSALS.has(reply.error)) tally.neverRead += 1;
      else if (reply.error === "accessibility_denied") this.stopWatching("waiting");
      return;
    }
    const read = windowTextOf(reply);
    if (!read) return;
    if (read.pid === this.options.ownPid || isNeverRead(read)) {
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

/** A `window-text` reply as the contract gives it, or null for any other shape. */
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

/** The Glance the engine takes, each field cut to the contract's most. */
function glanceOf(read: WindowText, id: string, now: number): Glance {
  return {
    id,
    taken_at: now / 1000,
    app: cut(read.app, 200),
    bundle_id: cut(read.bundleId ?? "", 300),
    title: cut(read.title ?? "", 1_000),
    url: read.url && read.url.length <= 4_096 ? read.url : null,
    text: cut(read.text, 50_000),
  };
}

/** At most `most` UTF-16 units of `text`, never ending on half a character: a surrogate pair cut
 * in two would leave a lone surrogate, which the engine can't keep. */
function cut(text: string, most: number): string {
  if (text.length <= most) return text;
  const last = text.charCodeAt(most - 1);
  return text.slice(0, last >= 0xd800 && last <= 0xdbff ? most - 1 : most);
}
