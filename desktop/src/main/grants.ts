// The permissions Atlas asks for (old Atlas apps/desktop/src/main/permissions.ts and
// grant-lapse.ts).
import { GRANT_KEYS, type GrantKey, type GrantState, type GrantStates } from "../preload/bridge";
import type { CoachGrantKey } from "../preload/permission-coach";
import type { GrantName, Grants, HelperAccess } from "./helper";
import { TAB_READ_BROWSERS } from "./meetings/detection-apps";

export type { GrantKey, GrantState, GrantStates };

/** A switch Atlas can clear from System Settings' list: every Mac permission but Automation,
 * whose clearing would take every app's with it. */
export type ClearableGrant = Exclude<GrantKey, "mic" | "browser_calls" | "folders">;

export interface GrantPorts {
  platform: string;
  /** The microphone as macOS or Windows reports it (`getMediaAccessStatus`). */
  micStatus(): string;
  /** The system's microphone prompt where it has one (`askForMediaAccess` on a Mac). */
  askMic(): Promise<void>;
  helper: {
    /** Shows `request`'s prompt from the running helper; its read may be an old answer. */
    grants(request?: GrantName, automationOf?: readonly string[]): Promise<Grants | null>;
    /** Starts a new helper, which takes in the switches turned on since the last one started. */
    restart(): void;
  };
  /** Every grant as macOS has it this moment, read by a helper started for it: the running one
   * keeps the answers it read first (AXIsProcessTrusted, CGPreflightScreenCaptureAccess). */
  grantsNow(automationOf: readonly string[]): Promise<Grants | null>;
  openExternal(url: string): Promise<void>;
  /** Clears Atlas's own switch for `key` from System Settings' list (`tccutil reset`), so macOS
   * adds Atlas afresh, off; quietly does nothing where it can't. */
  clearSwitch(key: ClearableGrant): Promise<void>;
  /** Whether macOS gives Atlas Full Disk Access, found by opening a file only it unlocks. */
  fullDiskAccess(): GrantState;
  folders: {
    /** Files' folders left in: allowed when each opens, refused when one the user was asked for
     * doesn't, not asked while one was never asked for. Never brings up a prompt. */
    state(): Promise<GrantState>;
    /** The user's press: opens each folder left in, one after another, so macOS shows its prompt
     * for each one never asked; resolves once every prompt is answered. */
    ask(): Promise<void>;
  };
  wait(ms: number): Promise<void>;
  /** Starts System Events out of sight: macOS reads an app's Automation only while it runs. */
  startSystemEvents(): Promise<void>;
  /** Sends the app (a bundle id) one harmless Apple event, which shows macOS's Automation prompt
   * when it was never answered; resolves once answered. */
  askAutomation(bundleId: string): Promise<void>;
  /** The helper's switches read off this launch: one read on later restarts the helper. */
  readOff: Set<HelperSwitch>;
  /** Whether macOS trusts Atlas.app itself for Accessibility (cross-checks child helper reads). */
  accessibilityTrusted?: () => boolean;
  /** Opens System Settings for a single list permission with the floating drag-to-allow coach. */
  coach?: (key: CoachGrantKey) => Promise<void>;
  /** Walks through list permissions in sequence with the floating drag-to-allow coach. */
  guide?: (keys: readonly GrantKey[]) => Promise<void>;
}

/** The switches the running helper itself uses: its key tap, typing and window reads. */
export type HelperSwitch = "accessibility" | "input_monitoring" | "screen_recording";
const HELPER_SWITCHES: readonly HelperSwitch[] = [
  "accessibility",
  "input_monitoring",
  "screen_recording",
];

export const isHelperSwitch = (key: GrantKey): key is HelperSwitch =>
  (HELPER_SWITCHES as readonly GrantKey[]).includes(key);

const PANE = "x-apple.systempreferences:com.apple.preference.security?";
const SETTINGS: Record<GrantKey, string> = {
  mic: `${PANE}Privacy_Microphone`,
  accessibility: `${PANE}Privacy_Accessibility`,
  input_monitoring: `${PANE}Privacy_ListenEvent`,
  screen_recording: `${PANE}Privacy_ScreenCapture`,
  // macOS lists system audio recording on the screen recording page.
  meeting_audio: `${PANE}Privacy_ScreenCapture`,
  browser_calls: `${PANE}Privacy_Automation`,
  folders: `${PANE}Privacy_FilesAndFolders`,
  full_disk_access: `${PANE}Privacy_AllFiles`,
};
/** How long macOS gets to list Atlas for a switch after the ask, before its page opens. */
const LISTED_AFTER_MS = 1_500;
const WINDOWS_MIC_SETTINGS = "ms-settings:privacy-microphone";
export const SYSTEM_EVENTS = "com.apple.systemevents";
const BROWSER_CALL_APPS: readonly string[] = [SYSTEM_EVENTS, ...TAB_READ_BROWSERS];

export interface GrantSnapshot {
  states: GrantStates;
  automation: Record<string, HelperAccess>;
}

function micState(status: string): GrantState {
  if (status === "granted") return "granted";
  if (status === "denied" || status === "restricted") return "denied";
  if (status === "not-determined") return "prompt";
  return "unknown";
}

/** A switch the helper read: on, or not on yet (macOS can't tell refused from not asked). */
const switchState = (on: boolean | undefined): GrantState =>
  on === undefined ? "unknown" : on ? "granted" : "prompt";

function accessState(access: HelperAccess | undefined): GrantState {
  if (access === "granted") return "granted";
  if (access === "denied") return "denied";
  if (access === "not_asked") return "prompt";
  return "unknown";
}

// A browser not running can't be read, so it counts once it runs.
function browserCallsState(automation: Record<string, HelperAccess> | undefined): GrantState {
  const systemEvents = accessState(automation?.[SYSTEM_EVENTS]);
  if (systemEvents === "unknown") return "unknown";
  const states = [
    systemEvents,
    ...TAB_READ_BROWSERS.map((app) => accessState(automation?.[app])).filter(
      (state) => state !== "unknown",
    ),
  ];
  if (states.includes("denied")) return "denied";
  if (states.includes("prompt")) return "prompt";
  return "granted";
}

// macOS takes seconds to answer the browsers' Automation, so only calls in the browser read it.
async function readMac(ports: GrantPorts, browserCalls: boolean): Promise<Grants | null> {
  if (!browserCalls) return ports.grantsNow([]);
  const first = await ports.grantsNow(BROWSER_CALL_APPS);
  if (first?.automation[SYSTEM_EVENTS] !== "not_running") return first;
  await ports.startSystemEvents();
  return (await ports.grantsNow(BROWSER_CALL_APPS)) ?? first;
}

// The running helper keeps the answers it read first, so a switch turned on needs a new helper.
// Tracks raw helper `false` too, so a helper that lagged behind an already-trusted Atlas.app still
// restarts once a fresh helper read catches up.
function takeInSwitches(ports: GrantPorts, now: GrantStates, read: Grants | null): void {
  let turnedOn = false;
  for (const key of HELPER_SWITCHES) {
    if (now[key] === "granted") turnedOn = ports.readOff.delete(key) || turnedOn;
    else if (readsOff(now[key]) || read?.[key] === false) ports.readOff.add(key);
  }
  if (turnedOn) ports.helper.restart();
}

/** Records that the running helper reported a switch off (for example, `armKeys` failed on a
 * cold boot or update relaunch) so the next fresh `granted` read restarts the stale helper. */
export function noteHelperSwitchOff(ports: Pick<GrantPorts, "readOff">, key: HelperSwitch): void {
  ports.readOff.add(key);
}

function accessibilityState(
  helperOn: boolean | undefined,
  mainTrusted: boolean | undefined,
): GrantState {
  if (helperOn === undefined) return "unknown";
  if (helperOn) return "granted";
  // When macOS already trusts Atlas.app itself, a false from the spawned child helper is a
  // transient attribution/TCC lag (not a user revocation): keep it unknown so we neither alarm
  // falsely nor wipe the real grant with `tccutil reset`.
  return mainTrusted ? "unknown" : "prompt";
}

function macStates(
  mic: GrantState,
  read: Grants | null,
  folders: GrantState,
  fullDisk: GrantState,
  mainAccessibilityTrusted?: boolean,
): GrantStates {
  return {
    mic,
    accessibility: accessibilityState(read?.accessibility, mainAccessibilityTrusted),
    input_monitoring: switchState(read?.input_monitoring),
    screen_recording: switchState(read?.screen_recording),
    meeting_audio: accessState(read?.meeting_audio),
    browser_calls: browserCallsState(read?.automation),
    folders,
    full_disk_access: fullDisk,
  };
}

/** Each permission in `keys` as it is now, plus the raw per-app Automation answers when
 * `browser_calls` was read. */
export async function readGrantsWithAutomation(
  ports: GrantPorts,
  keys: readonly GrantKey[] = GRANT_KEYS,
): Promise<GrantSnapshot> {
  const readBrowserCalls = keys.includes("browser_calls");
  const all = await readEvery(ports, readBrowserCalls);
  const states: GrantStates = { ...all.states };
  for (const key of GRANT_KEYS) if (!keys.includes(key)) states[key] = "unknown";
  return { states, automation: readBrowserCalls ? all.automation : {} };
}

/** Each permission in `keys` as it is now; one not named isn't read and says unknown, so a row
 * never waits on another's slow read. */
export async function readGrants(
  ports: GrantPorts,
  keys: readonly GrantKey[] = GRANT_KEYS,
): Promise<GrantStates> {
  return (await readGrantsWithAutomation(ports, keys)).states;
}

async function readEvery(ports: GrantPorts, browserCalls: boolean): Promise<GrantSnapshot> {
  const mic = micState(ports.micStatus());
  // Only a Mac gates the keys, the screen, its sound, other apps and its disk behind switches.
  if (ports.platform !== "darwin")
    return {
      states: {
        mic,
        accessibility: "granted",
        input_monitoring: "granted",
        screen_recording: "granted",
        meeting_audio: "granted",
        browser_calls: "granted",
        folders: "granted",
        full_disk_access: "granted",
      },
      automation: {},
    };
  const [read, folders] = await Promise.all([readMac(ports, browserCalls), ports.folders.state()]);
  const mainAccessibilityTrusted =
    read?.accessibility === false ? ports.accessibilityTrusted?.() : undefined;
  const states = macStates(mic, read, folders, ports.fullDiskAccess(), mainAccessibilityTrusted);
  takeInSwitches(ports, states, read);
  return { states, automation: read?.automation ?? {} };
}

const readsOff = (state: GrantState): boolean => state === "prompt" || state === "denied";

// A switch an older or differently signed Atlas left holds its signature: on there, off here, and
// macOS never asks again, so it is cleared while it reads off.
async function clearStale(ports: GrantPorts, key: ClearableGrant, now: GrantState): Promise<void> {
  if (readsOff(now)) await ports.clearSwitch(key);
}

/** Shows the permission's own prompt and says what it is now; where there's no prompt to show
 * (Windows, or one refused before), opens its settings page instead. */
export async function askGrant(ports: GrantPorts, key: GrantKey): Promise<GrantState> {
  if (key === "mic") {
    // macOS shows its prompt only to an app never asked; a refused one is turned on in Settings.
    if (micState(ports.micStatus()) === "prompt") await ports.askMic();
    const now = micState(ports.micStatus());
    if (now === "denied")
      await ports.openExternal(ports.platform === "win32" ? WINDOWS_MIC_SETTINGS : SETTINGS.mic);
    return now;
  }
  if (ports.platform !== "darwin") return "granted";
  switch (key) {
    case "accessibility":
    case "input_monitoring":
    case "screen_recording": {
      // macOS's prompt only lists Atlas, and only the user switches it on in System Settings, so a
      // switch not read on opens its page a moment after the ask: opened at once, its list lacked
      // Atlas. Never wipe Accessibility with `tccutil reset` when Atlas.app itself is already
      // trusted; restart the helper so it re-inherits the active grant.
      const fresh = await ports.grantsNow([]);
      const was =
        key === "accessibility"
          ? accessibilityState(
              fresh?.accessibility,
              fresh?.accessibility === false ? ports.accessibilityTrusted?.() : undefined,
            )
          : switchState(fresh?.[key]);
      if (key === "accessibility" && fresh?.accessibility === false && was === "unknown") {
        ports.readOff.add("accessibility");
        ports.helper.restart();
        return "unknown";
      }
      await clearStale(ports, key, was);
      if (was !== "granted" && ports.coach) {
        await ports.coach(key);
        return was;
      }
      const asked = ports.helper.grants(key).catch(() => null);
      if (was !== "granted") {
        // macOS's prompt can hold the helper until it's answered, so the ask is never awaited.
        await Promise.race([asked, ports.wait(LISTED_AFTER_MS)]);
        await openGrantSettings(ports, key);
      }
      return was;
    }
    case "meeting_audio": {
      await clearStale(ports, key, (await readGrants(ports, [key])).meeting_audio);
      await ports.helper.grants(key);
      const now = (await readGrants(ports, [key])).meeting_audio;
      if (now === "denied") await openGrantSettings(ports, key);
      return now;
    }
    case "browser_calls": {
      const read = await readMac(ports, true);
      for (const app of BROWSER_CALL_APPS) {
        if (read?.automation[app] === "not_asked") await ports.askAutomation(app);
      }
      const now = (await readGrants(ports, [key])).browser_calls;
      if (now === "denied") await openGrantSettings(ports, key);
      return now;
    }
    case "folders": {
      // macOS shows each folder's prompt once; one refused before is turned on in Settings.
      await ports.folders.ask();
      const now = await ports.folders.state();
      if (now === "denied") await openGrantSettings(ports, key);
      return now;
    }
    case "full_disk_access": {
      // macOS has no prompt for it: the user switches Atlas on in System Settings.
      await clearStale(ports, key, ports.fullDiskAccess());
      if (ports.fullDiskAccess() !== "granted") {
        if (ports.coach) await ports.coach(key);
        else await openGrantSettings(ports, key);
      }
      return ports.fullDiskAccess();
    }
    default: {
      const _exhaustive: never = key;
      return _exhaustive;
    }
  }
}

/** Where this computer's microphone access is turned on: System Settings' Microphone page on a
 * Mac, Windows' microphone privacy page, or null on Linux where there is no OS mic gate. */
export const micSettingsUrl = (platform: string): string | null =>
  platform === "darwin" ? SETTINGS.mic : platform === "win32" ? WINDOWS_MIC_SETTINGS : null;

/** Where Atlas is let see the screen: Screen Recording on a Mac. */
export const screenSettingsUrl = (platform: string = process.platform): string | null =>
  platform === "darwin" ? SETTINGS.screen_recording : null;

/** Where Atlas is let type into other apps: Accessibility on a Mac. */
export const typingSettingsUrl = (platform: string = process.platform): string | null =>
  platform === "darwin" ? SETTINGS.accessibility : null;

/** Where the input device and its level are chosen: Sound's Input page on a Mac, Windows' sound
 * page, or null on Linux. */
export const soundSettingsUrl = (platform: string): string | null =>
  platform === "darwin"
    ? "x-apple.systempreferences:com.apple.preference.sound?input"
    : platform === "win32"
      ? "ms-settings:sound"
      : null;

/** Opens the System Settings page the permission is turned on in (a Mac's only). */
export async function openGrantSettings(ports: GrantPorts, key: GrantKey): Promise<void> {
  if (ports.platform === "darwin") await ports.openExternal(SETTINGS[key]);
}

/** The permissions allowed before that now read as not allowed; unknown is never a loss. */
export function lapsed(seen: readonly GrantKey[], now: GrantStates): GrantKey[] {
  return seen.filter((key) => now[key] === "prompt" || now[key] === "denied");
}

/** Automation bundle ids from `seen` that now explicitly read denied or not asked (`not_running`
 * and unread apps are unknown, never a lapse). */
function lapsedAutomation(
  seen: readonly string[],
  automation: Record<string, HelperAccess>,
): string[] {
  return seen.filter((app) => readsOff(accessState(automation[app])));
}

/** `seen` plus each Automation target in `BROWSER_CALL_APPS` that reads granted now. */
export function withGrantedAutomation(
  seen: readonly string[],
  automation: Record<string, HelperAccess>,
): string[] {
  return [
    ...seen,
    ...BROWSER_CALL_APPS.filter((app) => automation[app] === "granted" && !seen.includes(app)),
  ];
}

/** What Automation targets stay remembered after `Not now`: still-off ones are let go, while each
 * currently granted one is kept. */
export function rememberedAutomationAfter(
  seen: readonly string[],
  automation: Record<string, HelperAccess>,
): string[] {
  const lost = new Set(lapsedAutomation(seen, automation));
  return withGrantedAutomation(
    seen.filter((app) => !lost.has(app)),
    automation,
  );
}

/** Whether `browser_calls` actually lost a previously granted Automation target. Opening a
 * different browser that was never asked before is not a lapse. */
export function browserCallsLapsed(
  grantsSeen: readonly GrantKey[],
  automationSeen: readonly string[] | undefined,
  snapshot: GrantSnapshot,
): boolean {
  if (!grantsSeen.includes("browser_calls")) return false;
  if (Object.keys(snapshot.automation).length === 0) return false;
  const tracked = automationSeen ?? [SYSTEM_EVENTS];
  return lapsedAutomation(tracked, snapshot.automation).length > 0;
}

/** Like `lapsed`, but judges `browser_calls` per granted Automation target rather than collapsing
 * every newly opened never-asked browser into a revoked permission. */
export function lapsedWithAutomation(
  seen: readonly GrantKey[],
  automationSeen: readonly string[] | undefined,
  snapshot: GrantSnapshot,
): GrantKey[] {
  return seen.filter((key) =>
    key === "browser_calls"
      ? browserCallsLapsed(seen, automationSeen, snapshot)
      : readsOff(snapshot.states[key]),
  );
}

/** What is remembered as allowed after the launch check reads `now`: a lost one is let go, so it
 * is told once, and each one allowed now is kept. */
export function rememberedAfter(seen: readonly GrantKey[], now: GrantStates): GrantKey[] {
  const lost = new Set(lapsed(seen, now));
  return withAllowed(
    seen.filter((key) => !lost.has(key)),
    now,
  );
}

/** `seen` and each permission allowed in `now`, in order; nothing is let go. */
export function withAllowed(seen: readonly GrantKey[], now: GrantStates): GrantKey[] {
  return [...seen, ...GRANT_KEYS.filter((key) => now[key] === "granted" && !seen.includes(key))];
}
