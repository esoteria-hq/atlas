// Microphone ownership plus browser tabs, window titles and calendar evidence detect live calls.
import { execFile } from "node:child_process";
import { helperEnvironment } from "../helper/unpacking";
import type { Meeting } from "../../contract/generated";
import { browserName, CALL_APPS, roomUrls, titleRoom } from "./detection-apps";
export type ProbeCommand = (binary: string, args: string[]) => Promise<string | null>;
export interface CallReading {
  signal: string | null;
  known: boolean;
  complete: boolean;
}
const run: ProbeCommand = (binary, args) =>
  new Promise((resolve) =>
    execFile(
      binary,
      args,
      { timeout: 4000, maxBuffer: 64 * 1024, windowsHide: true, env: helperEnvironment() },
      (error, stdout) => resolve(error ? null : stdout.trim()),
    ),
  );
/** Check Zoom's muted-call process every 6th idle poll (30 s) when no mic is held and no meeting
 * is live or starting soon. */
const IDLE_ZOOM_POLL_INTERVAL = 6;
const UPCOMING_MEETING_MS = 5 * 60_000;

function hasLiveOrUpcomingMeeting(meetings: readonly Meeting[], now: number): boolean {
  return meetings.some(
    (m) =>
      !m.all_day &&
      !m.declined &&
      Date.parse(m.start) <= now + UPCOMING_MEETING_MS &&
      Date.parse(m.end) > now,
  );
}

export class CallDetector {
  private prior: string | null = null;
  private tabHolds = 0;
  private idleZoomPolls = 0;
  constructor(
    private readonly binary: string,
    private readonly probe: ProbeCommand = run,
    private readonly platform: string = process.platform,
  ) {}
  async read(meetings: readonly Meeting[], recording = false): Promise<CallReading> {
    if (this.platform !== "darwin" && this.platform !== "win32") {
      return { signal: null, known: false, complete: false };
    }
    const answer = await this.probe(this.binary, ["mic-holder"]);
    const holders = answer?.split("\n").filter(Boolean) ?? [];
    holders.sort((a, b) => Number(CALL_APPS.test(b)) - Number(CALL_APPS.test(a)));
    for (const holder of holders) {
      if (CALL_APPS.test(holder)) return this.found(/zoom/i.test(holder) ? "zoom" : holder, true);
      const browser = browserName(holder);
      if (
        browser ||
        (this.platform === "win32" &&
          /^(chrome|msedge|arc|firefox|brave|opera|vivaldi)\.exe$/i.test(holder))
      ) {
        const tabs = await this.tabs(browser);
        const urls = roomUrls(tabs ?? "");
        const old = this.prior?.startsWith(`${holder}|`)
          ? this.prior.slice(holder.length + 1)
          : null;
        const active = urls.length > 1 ? roomUrls((await this.activeTab(browser)) ?? "")[0] : null;
        const url =
          (active && urls.includes(active) ? active : old && urls.includes(old) ? old : urls[0]) ??
          null;
        if (url) return this.found(`${holder}|${url}`, this.platform === "darwin" && !active);
        const complete = tabs !== null && this.platform === "darwin";
        if (complete) continue;
        const titles = await this.titles(browser);
        const room = titleRoom(titles ?? "");
        if (room) return this.found(`${holder}|${room}`, false);
        if (old) return this.found(`${holder}|${old}`, false);
        const now = Date.now();
        const live = meetings.find(
          (m) =>
            !m.all_day &&
            !m.declined &&
            Date.parse(m.start) <= now &&
            Date.parse(m.end) > now &&
            m.join_url,
        );
        if (live?.join_url) return this.found(`${holder}|${live.join_url}`, false);
        return { signal: null, known: false, complete: false };
      }
    }
    const idle =
      holders.length === 0 &&
      !recording &&
      this.prior !== "zoom" &&
      !hasLiveOrUpcomingMeeting(meetings, Date.now());
    const checkZoom = !idle || this.idleZoomPolls === 0;
    this.idleZoomPolls = idle ? (this.idleZoomPolls + 1) % IDLE_ZOOM_POLL_INTERVAL : 0;
    if (checkZoom) {
      const zoom =
        this.platform === "darwin"
          ? await this.probe("/usr/bin/pgrep", ["-x", "CptHost"])
          : await this.probe("tasklist.exe", ["/FI", "IMAGENAME eq CptHost.exe", "/NH"]);
      if (this.platform === "darwin" ? !!zoom : /CptHost\.exe/i.test(zoom ?? ""))
        return this.found("zoom", true);
    }
    if (answer === null) return { signal: null, known: false, complete: false };
    if (recording && this.prior?.includes("|") && this.tabHolds < 60) {
      const holder = this.prior.split("|")[0] ?? "";
      const tabs = await this.tabs(browserName(holder));
      if (roomUrls(tabs ?? "").includes(this.prior.slice(holder.length + 1))) {
        this.tabHolds++;
        return { signal: this.prior, known: true, complete: false };
      }
    }
    this.prior = null;
    return { signal: null, known: true, complete: this.platform === "darwin" };
  }
  private found(signal: string, complete: boolean): CallReading {
    this.prior = signal;
    this.tabHolds = 0;
    this.idleZoomPolls = 0;
    return { signal, known: true, complete };
  }
  private tabs(browser: string | null): Promise<string | null> {
    if (this.platform === "win32") return this.probe(this.binary, ["browser-url"]);
    if (!browser) return Promise.resolve(null);
    const script = `if application "${browser}" is running then\ntell application "${browser}" to get URL of tabs of windows\nend if`;
    return this.probe("/usr/bin/osascript", ["-e", script]);
  }
  private activeTab(browser: string | null): Promise<string | null> {
    if (this.platform === "win32") return this.probe(this.binary, ["browser-url"]);
    if (!browser) return Promise.resolve(null);
    const tab = browser === "Safari" ? "current tab" : "active tab";
    return this.probe("/usr/bin/osascript", [
      "-e",
      `if application "${browser}" is running then\ntell application "${browser}" to get URL of ${tab} of front window\nend if`,
    ]);
  }
  private titles(browser: string | null): Promise<string | null> {
    if (this.platform === "win32")
      return this.probe("powershell.exe", [
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "Get-Process | Where-Object {$_.MainWindowTitle} | ForEach-Object {$_.MainWindowTitle}",
      ]);
    if (!browser) return Promise.resolve(null);
    return this.probe("/usr/bin/osascript", [
      "-e",
      `tell application "System Events" to tell process "${browser}" to get name of windows`,
    ]);
  }
}
