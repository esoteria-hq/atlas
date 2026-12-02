// The permissions Atlas asks for (old Atlas apps/desktop/src/main/permissions.ts and
// grant-lapse.ts): the microphone, and on a Mac the Accessibility and Input Monitoring switches the
// keys need, Screen Recording (Compose's picture of the front window), meeting audio (a recorded
// call's other side), calls in the browser (Automation of System Events and each browser meeting
// detection reads), the folders Files reads (macOS's own prompt for each, shown only by the user's
// press) and Full Disk Access (iMessage, Commands). Each reads as granted, denied, not asked yet
// ("prompt") or unknown (this computer can't tell, which never holds the user up). Asking shows
// the system's own prompt; a switch macOS only lets the user turn on in System Settings reads
// "prompt" until they do. Every Turn on while a switch reads off first clears Atlas's own entry
// from System Settings' list, so a switch an older or differently signed Atlas left there (on in
// the list, off here) never has to be removed and added by hand.
import { GRANT_KEYS, type GrantKey, type GrantState, type GrantStates } from "../preload/bridge";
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
  /** Resolves after `ms`. */
  wait(ms: number): Promise<void>;
  /** Starts System Events out of sight: macOS reads an app's Automation only while it runs. */
  startSystemEvents(): Promise<void>;
  /** Sends the app (a bundle id) one harmless Apple event, which shows macOS's Automation prompt
   * when it was never answered; resolves once answered. */
  askAutomation(bundleId: string): Promise<void>;
  /** The helper's switches read off this launch: one read on later restarts the helper. */
  readOff: Set<HelperSwitch>;
}

/** The switches the running helper itself uses: its key tap, typing and window reads. */
export type HelperSwitch = "accessibility" | "input_monitoring" | "screen_recording";
const HELPER_SWITCHES: readonly HelperSwitch[] = [
  "accessibility",
  "input_monitoring",
  "screen_recording",
];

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
const SYSTEM_EVENTS = "com.apple.systemevents";
/** Whose Automation calls in the browser need. */
const BROWSER_CALL_APPS = [SYSTEM_EVENTS, ...TAB_READ_BROWSERS];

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

/** System Events' Automation and each running browser's: refused when any is, not asked when any
 * is, allowed when all are. A browser not running can't be read, so it counts once it runs. */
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

/** A fresh read, with the browsers' Automation only for calls in the browser: macOS takes seconds
 * to answer it (live 2026-11-07), and no other row needs it. System Events is started first when
 * it wasn't running. */
async function readMac(ports: GrantPorts, browserCalls: boolean): Promise<Grants | null> {
  if (!browserCalls) return ports.grantsNow([]);
  const first = await ports.grantsNow(BROWSER_CALL_APPS);
  if (first?.automation[SYSTEM_EVENTS] !== "not_running") return first;
  await ports.startSystemEvents();
  return (await ports.grantsNow(BROWSER_CALL_APPS)) ?? first;
}

/** Restarts the running helper once a switch it uses, read off earlier this launch, reads on: it
 * keeps the answers it read first, so its keys, typing and window reads would stay shut until
 * Atlas reopened. */
function takeInSwitches(ports: GrantPorts, now: GrantStates): void {
  let turnedOn = false;
  for (const key of HELPER_SWITCHES) {
    if (now[key] === "granted") turnedOn = ports.readOff.delete(key) || turnedOn;
    else if (readsOff(now[key])) ports.readOff.add(key);
  }
  if (turnedOn) ports.helper.restart();
}

function macStates(
  mic: GrantState,
  read: Grants | null,
  folders: GrantState,
  fullDisk: GrantState,
): GrantStates {
  return {
    mic,
    accessibility: switchState(read?.accessibility),
    input_monitoring: switchState(read?.input_monitoring),
    screen_recording: switchState(read?.screen_recording),
    meeting_audio: accessState(read?.meeting_audio),
    browser_calls: browserCallsState(read?.automation),
    folders,
    full_disk_access: fullDisk,
  };
}

/** Each permission in `keys` as it is now; one not named isn't read and says unknown, so a row
 * never waits on another's slow read. */
export async function readGrants(
  ports: GrantPorts,
  keys: readonly GrantKey[] = GRANT_KEYS,
): Promise<GrantStates> {
  const all = await readEvery(ports, keys.includes("browser_calls"));
  const read: GrantStates = { ...all };
  for (const key of GRANT_KEYS) if (!keys.includes(key)) read[key] = "unknown";
  return read;
}

async function readEvery(ports: GrantPorts, browserCalls: boolean): Promise<GrantStates> {
  const mic = micState(ports.micStatus());
  // Only a Mac gates the keys, the screen, its sound, other apps and its disk behind switches.
  if (ports.platform !== "darwin")
    return {
      mic,
      accessibility: "granted",
      input_monitoring: "granted",
      screen_recording: "granted",
      meeting_audio: "granted",
      browser_calls: "granted",
      folders: "granted",
      full_disk_access: "granted",
    };
  const [read, folders] = await Promise.all([readMac(ports, browserCalls), ports.folders.state()]);
  const now = macStates(mic, read, folders, ports.fullDiskAccess());
  takeInSwitches(ports, now);
  return now;
}

/** Off, as macOS said it: an unknown state is never cleared. */
const readsOff = (state: GrantState): boolean => state === "prompt" || state === "denied";

/** Clears Atlas's own switch from System Settings' list while it reads off: one an older or
 * differently signed Atlas left holds that app's signature, so it reads on there, off here, and
 * macOS never asks again (live 2026-10-22 and 2026-11-13: the user had to press −, then +). Reads
 * are fresh, so a switch the user has really turned on reads on and is never cleared. */
async function clearStale(ports: GrantPorts, key: ClearableGrant, now: GrantState): Promise<void> {
  if (readsOff(now)) await ports.clearSwitch(key);
}

/** Shows the permission's own prompt and says what it is now. Windows has no prompt to show: a
 * refused microphone opens its privacy settings instead. One macOS shows no prompt for, or no
 * longer will (refused before), opens its page in System Settings. */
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
      // Turn on clears an older Atlas's switch, so macOS's prompt adds Atlas afresh. The prompt
      // only lists Atlas, and only the user can switch it on, in System Settings: so a switch
      // not read on opens its page (user, 2026-11-07), unknown included. Only the switches are
      // read, not the browsers' Automation, and macOS's prompt, which can hold the helper until
      // it's answered, is never waited on. The page opens a moment after the ask, though: opened
      // at once, System Settings loaded its list before macOS had put Atlas back in it, and the
      // user found no Atlas to switch on (live 2026-11-13, Screen Recording).
      const was = switchState((await ports.grantsNow([]))?.[key]);
      await clearStale(ports, key, was);
      const asked = ports.helper.grants(key).catch(() => null);
      if (was !== "granted") {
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
      if (ports.fullDiskAccess() !== "granted") await openGrantSettings(ports, key);
      return ports.fullDiskAccess();
    }
    default: {
      const _exhaustive: never = key;
      return _exhaustive;
    }
  }
}

/** Where this computer's microphone access is turned on: System Settings' Microphone page on a
 * Mac, Windows' microphone privacy page. */
export const micSettingsUrl = (platform: string): string =>
  platform === "win32" ? WINDOWS_MIC_SETTINGS : SETTINGS.mic;

/** Where Atlas is let see the screen: Screen Recording on a Mac (P18's `Allow`). */
export const screenSettingsUrl = (): string => SETTINGS.screen_recording;

/** Where Atlas is let type into other apps: Accessibility on a Mac (P8's `Allow typing`). */
export const typingSettingsUrl = (): string => SETTINGS.accessibility;

/** Where the input device and its level are chosen (P8's `Sound settings`): Sound's Input page on
 * a Mac, Windows' sound page. */
export const soundSettingsUrl = (platform: string): string =>
  platform === "win32"
    ? "ms-settings:sound"
    : "x-apple.systempreferences:com.apple.preference.sound?input";

/** Opens the System Settings page the permission is turned on in (a Mac's only). */
export async function openGrantSettings(ports: GrantPorts, key: GrantKey): Promise<void> {
  if (ports.platform === "darwin") await ports.openExternal(SETTINGS[key]);
}

/** The permissions allowed before that now read as not allowed; unknown is never a loss. */
export function lapsed(seen: readonly GrantKey[], now: GrantStates): GrantKey[] {
  return seen.filter((key) => now[key] === "prompt" || now[key] === "denied");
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
