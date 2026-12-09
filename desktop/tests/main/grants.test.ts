// The permissions Atlas asks for (ported from old Atlas permissions.ts and grant-lapse.ts).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  askGrant,
  type ClearableGrant,
  type GrantPorts,
  type GrantState,
  type GrantStates,
  lapsed,
  lapsedWithAutomation,
  micSettingsUrl,
  openGrantSettings,
  readGrants,
  readGrantsWithAutomation,
  rememberedAfter,
  soundSettingsUrl,
  typingSettingsUrl,
} from "../../src/main/grants";
import type { HelperAccess } from "../../src/main/helper";
import { grantsFrom } from "../../src/main/helper/commands";

vi.mock("electron", () => ({ app: { isPackaged: false, getAppPath: () => "" } }));

const PANE = "x-apple.systempreferences:com.apple.preference.security?";
const SYSTEM_EVENTS = "com.apple.systemevents";
const CHROME = "com.google.Chrome";

interface MacNow {
  mic: string;
  accessibility: boolean;
  input_monitoring: boolean;
  screen_recording: boolean;
  meeting_audio: HelperAccess;
  automation: Record<string, HelperAccess>;
  fullDisk: "granted" | "prompt" | "unknown";
  folders: GrantState;
  foldersAnswer: GrantState;
}

/**
 * The running helper keeps its first answer (AXIsProcessTrusted's cache); a read comes from a
 * helper started for it.
 */
function mac(change: Partial<MacNow> = {}) {
  const now: MacNow = {
    mic: "not-determined",
    accessibility: false,
    input_monitoring: false,
    screen_recording: false,
    meeting_audio: "not_asked",
    automation: { [SYSTEM_EVENTS]: "not_asked" },
    fullDisk: "prompt",
    folders: "prompt",
    foldersAnswer: "granted",
    ...change,
  };
  const did: string[] = [];
  const opened: string[] = [];
  const openedAtWait: string[][] = [];
  const automationRead: string[] = [];
  const read = (state: MacNow, automationOf: readonly string[]) => {
    automationRead.push(...automationOf);
    const automation: Record<string, HelperAccess> = {};
    for (const app of automationOf) automation[app] = state.automation[app] ?? "not_running";
    return {
      accessibility: state.accessibility,
      input_monitoring: state.input_monitoring,
      screen_recording: state.screen_recording,
      meeting_audio: state.meeting_audio,
      automation,
    };
  };
  const firstRead = structuredClone(now);
  const ports: GrantPorts = {
    platform: "darwin",
    micStatus: () => now.mic,
    askMic: async () => {
      did.push("prompt mic");
      now.mic = "granted";
    },
    helper: {
      grants: async (request, automationOf = []) => {
        if (request) did.push(`prompt ${request}`);
        return read(firstRead, automationOf);
      },
      restart: () => {
        did.push("restart helper");
      },
    },
    grantsNow: async (automationOf) => read(now, automationOf),
    openExternal: async (url) => {
      opened.push(url);
    },
    clearSwitch: async (key: ClearableGrant) => {
      did.push(`clear ${key}`);
    },
    fullDiskAccess: () => now.fullDisk,
    folders: {
      state: async () => now.folders,
      ask: async () => {
        did.push("ask folders");
        now.folders = now.foldersAnswer;
      },
    },
    wait: async () => {
      openedAtWait.push([...opened]);
    },
    startSystemEvents: async () => {
      did.push("start System Events");
      now.automation[SYSTEM_EVENTS] ??= "not_asked";
    },
    askAutomation: async (app) => {
      did.push(`ask ${app}`);
    },
    readOff: new Set(),
  };
  return { ports, now, did, opened, openedAtWait, automationRead };
}

const NOT_BROWSER_CALLS = [
  "mic",
  "accessibility",
  "input_monitoring",
  "screen_recording",
  "meeting_audio",
  "folders",
  "full_disk_access",
] as const;

describe("reading the permissions", () => {
  it("reads every permission: the microphone from macOS, the rest from the helper and the disk", async () => {
    const { ports } = mac({
      mic: "granted",
      accessibility: true,
      screen_recording: true,
      meeting_audio: "granted",
      automation: { [SYSTEM_EVENTS]: "granted", [CHROME]: "granted" },
      fullDisk: "granted",
    });

    expect(await readGrants(ports)).toEqual({
      mic: "granted",
      accessibility: "granted",
      input_monitoring: "prompt",
      screen_recording: "granted",
      meeting_audio: "granted",
      browser_calls: "granted",
      folders: "prompt",
      full_disk_access: "granted",
    });
  });

  it("reads System Events' and the browsers' Automation in the same read", async () => {
    const named: string[][] = [];
    const ports: GrantPorts = {
      ...mac().ports,
      grantsNow: async (automationOf) => {
        named.push([...automationOf]);
        return grantsFrom({
          meeting_audio: "denied",
          automation: { [SYSTEM_EVENTS]: "granted", [CHROME]: "denied" },
        });
      },
    };

    const read = await readGrants(ports);

    expect(read.meeting_audio).toBe("denied");
    expect(read.browser_calls).toBe("denied");
    expect(named).toEqual([expect.arrayContaining([SYSTEM_EVENTS, CHROME])]);
  });

  it("a read of the other rows asks for no app's Automation", async () => {
    const { ports, automationRead } = mac({
      accessibility: true,
      automation: { [SYSTEM_EVENTS]: "granted", [CHROME]: "granted" },
    });

    const read = await readGrants(ports, NOT_BROWSER_CALLS);

    expect(automationRead).toEqual([]);
    expect(read.accessibility).toBe("granted");
    expect(read.meeting_audio).toBe("prompt");
    expect(read.browser_calls).toBe("unknown");
  });

  it("calls in the browser read System Events' and the browsers' Automation", async () => {
    const { ports, automationRead } = mac({
      automation: { [SYSTEM_EVENTS]: "granted", [CHROME]: "granted" },
    });

    expect((await readGrants(ports, ["browser_calls"])).browser_calls).toBe("granted");
    expect(automationRead).toEqual(expect.arrayContaining([SYSTEM_EVENTS, CHROME]));
  });

  it("reads a switch turned on since the helper started: every read is a fresh one", async () => {
    const { ports, now } = mac();
    expect((await readGrants(ports)).accessibility).toBe("prompt");

    now.accessibility = true;

    expect((await readGrants(ports)).accessibility).toBe("granted");
  });

  it("restarts the running helper once a switch it uses turns on, so its keys and window reads work", async () => {
    const { ports, now, did } = mac();
    await readGrants(ports);
    expect(did).toEqual([]);

    now.input_monitoring = true;
    now.screen_recording = true;
    await readGrants(ports);
    await readGrants(ports);

    expect(did).toEqual(["restart helper"]);
  });

  it("never restarts a helper whose switches were on from the start", async () => {
    const { ports, did } = mac({ accessibility: true, input_monitoring: true });
    await readGrants(ports);
    await readGrants(ports);
    expect(did).toEqual([]);
  });

  it("starts System Events out of sight when it isn't running, then reads again", async () => {
    const { ports, did } = mac({ automation: {} });

    expect((await readGrants(ports)).browser_calls).toBe("prompt");
    expect(did).toEqual(["start System Events"]);
  });

  it("calls in the browser: a browser not running doesn't count; one not asked yet does", async () => {
    const { ports, now } = mac({ automation: { [SYSTEM_EVENTS]: "granted" } });
    expect((await readGrants(ports)).browser_calls).toBe("granted");

    now.automation[CHROME] = "not_asked";
    expect((await readGrants(ports)).browser_calls).toBe("prompt");
  });

  it("a refused microphone is denied; what the helper can't read is unknown", async () => {
    const { ports } = mac({ mic: "denied", fullDisk: "unknown" });
    const quiet: GrantPorts = { ...ports, grantsNow: async () => null };

    expect(await readGrants(quiet)).toEqual({
      mic: "denied",
      accessibility: "unknown",
      input_monitoring: "unknown",
      screen_recording: "unknown",
      meeting_audio: "unknown",
      browser_calls: "unknown",
      folders: "prompt",
      full_disk_access: "unknown",
    });
  });

  it("treats helper accessibility false as unknown when Atlas.app itself is trusted, and restarts helper once helper catches up", async () => {
    const { ports, now, did } = mac({ accessibility: false });
    ports.accessibilityTrusted = () => true;

    expect((await readGrants(ports, ["accessibility"])).accessibility).toBe("unknown");
    expect(did).toEqual([]);

    now.accessibility = true;
    expect((await readGrants(ports, ["accessibility"])).accessibility).toBe("granted");
    expect(did).toEqual(["restart helper"]);
  });

  it("on Windows only the microphone is asked; the rest need nothing", async () => {
    const ports: GrantPorts = { ...mac({ mic: "granted" }).ports, platform: "win32" };
    expect(await readGrants(ports)).toEqual({
      mic: "granted",
      accessibility: "granted",
      input_monitoring: "granted",
      screen_recording: "granted",
      meeting_audio: "granted",
      browser_calls: "granted",
      folders: "granted",
      full_disk_access: "granted",
    });
  });
});

describe("asking for a permission", () => {
  it("asks macOS for the microphone and says what it is now", async () => {
    const { ports, did } = mac();
    expect(await askGrant(ports, "mic")).toBe("granted");
    expect(did).toEqual(["prompt mic"]);
  });

  // macOS shows its prompt only to an app never asked.
  it("a refused microphone opens its page in System Settings instead of asking again", async () => {
    const { ports, did, opened } = mac({ mic: "denied" });
    expect(await askGrant(ports, "mic")).toBe("denied");
    expect(did).toEqual([]);
    expect(opened).toEqual([`${PANE}Privacy_Microphone`]);
  });

  // macOS's prompt only lists Atlas and offers its own Open System Settings, often behind the
  // window.
  it("a first Turn on clears an old switch, shows macOS's prompt and opens the switch's page", async () => {
    const { ports, did, opened } = mac();

    expect(await askGrant(ports, "accessibility")).toBe("prompt");
    expect(await askGrant(ports, "input_monitoring")).toBe("prompt");
    expect(await askGrant(ports, "screen_recording")).toBe("prompt");
    expect(did).toEqual([
      "clear accessibility",
      "prompt accessibility",
      "clear input_monitoring",
      "prompt input_monitoring",
      "clear screen_recording",
      "prompt screen_recording",
    ]);
    expect(opened).toEqual([
      `${PANE}Privacy_Accessibility`,
      `${PANE}Privacy_ListenEvent`,
      `${PANE}Privacy_ScreenCapture`,
    ]);
  });

  // macOS's Screen Recording prompt can hold the helper ~20 s, so Turn on never waits on it.
  it("a prompt macOS holds open doesn't hold Turn on: the page opens and the press ends", async () => {
    const { ports, did, opened } = mac();
    ports.helper.grants = async (request) => {
      if (request) did.push(`prompt ${request}`);
      return new Promise<never>(() => {});
    };

    expect(await askGrant(ports, "screen_recording")).toBe("prompt");

    expect(did).toEqual(["clear screen_recording", "prompt screen_recording"]);
    expect(opened).toEqual([`${PANE}Privacy_ScreenCapture`]);
  });

  // System Settings can show a switch on that reads off here, so Turn on clears Atlas's entry
  // first.
  it("a later Turn on still off clears the switch again, asks again and opens its page", async () => {
    const { ports, did, opened } = mac();
    await askGrant(ports, "accessibility");
    did.length = 0;
    opened.length = 0;

    expect(await askGrant(ports, "accessibility")).toBe("prompt");

    expect(did).toEqual(["clear accessibility", "prompt accessibility"]);
    expect(opened).toEqual([`${PANE}Privacy_Accessibility`]);
  });

  // System Settings opened at once can load its list before macOS has put Atlas back in it.
  it("Turn on asks macOS first and gives it a moment before System Settings opens", async () => {
    const { ports, did, opened, openedAtWait } = mac();
    ports.helper.grants = async (request) => {
      if (request) did.push(`prompt ${request}`);
      return new Promise<never>(() => {});
    };

    await askGrant(ports, "screen_recording");

    expect(did).toEqual(["clear screen_recording", "prompt screen_recording"]);
    expect(openedAtWait).toEqual([[]]);
    expect(opened).toEqual([`${PANE}Privacy_ScreenCapture`]);
  });

  it("a switch already on is neither cleared nor sent to System Settings", async () => {
    const { ports, did, opened } = mac({ screen_recording: true });
    expect(await askGrant(ports, "screen_recording")).toBe("granted");
    expect(did).toEqual(["prompt screen_recording"]);
    expect(opened).toEqual([]);
  });

  it("never clears Accessibility with tccutil when Atlas.app itself is already trusted, and restarts helper instead", async () => {
    const { ports, did, opened } = mac({ accessibility: false });
    ports.accessibilityTrusted = () => true;

    expect(await askGrant(ports, "accessibility")).toBe("unknown");
    expect(did).toEqual(["restart helper"]);
    expect(opened).toEqual([]);
  });

  it("never clears a switch it can't read, and still opens its page", async () => {
    const { ports, did, opened } = mac();
    const blind: GrantPorts = { ...ports, grantsNow: async () => null };

    await askGrant(blind, "screen_recording");

    expect(did).toEqual(["prompt screen_recording"]);
    expect(opened).toEqual([`${PANE}Privacy_ScreenCapture`]);
  });

  it("meeting audio: clears an old switch, shows macOS's prompt, and opens System Settings once refused", async () => {
    const { ports, now, did, opened, automationRead } = mac();
    expect(await askGrant(ports, "meeting_audio")).toBe("prompt");
    expect(did).toEqual(["clear meeting_audio", "prompt meeting_audio"]);
    expect(opened).toEqual([]);
    expect(automationRead).toEqual([]);

    now.meeting_audio = "denied";
    expect(await askGrant(ports, "meeting_audio")).toBe("denied");
    expect(opened).toEqual([`${PANE}Privacy_ScreenCapture`]);
  });

  it("calls in the browser: asks System Events and each running browser not asked yet, never one already allowed", async () => {
    const { ports, did, opened } = mac({
      automation: {
        [SYSTEM_EVENTS]: "not_asked",
        [CHROME]: "not_asked",
        "com.apple.Safari": "granted",
      },
    });

    await askGrant(ports, "browser_calls");

    expect(did).toEqual([`ask ${SYSTEM_EVENTS}`, `ask ${CHROME}`]);
    expect(opened).toEqual([]);
  });

  it("calls in the browser: one refused opens Automation in System Settings, where macOS asks no more", async () => {
    const { ports, did, opened } = mac({
      automation: { [SYSTEM_EVENTS]: "granted", [CHROME]: "denied" },
    });

    expect(await askGrant(ports, "browser_calls")).toBe("denied");
    expect(did).toEqual([]);
    expect(opened).toEqual([`${PANE}Privacy_Automation`]);
  });

  it("Full Disk Access has no prompt: an old switch is cleared and System Settings opens on it", async () => {
    const { ports, now, did, opened } = mac();
    expect(await askGrant(ports, "full_disk_access")).toBe("prompt");
    expect(did).toEqual(["clear full_disk_access"]);
    expect(opened).toEqual([`${PANE}Privacy_AllFiles`]);

    did.length = 0;
    opened.length = 0;
    now.fullDisk = "granted";
    expect(await askGrant(ports, "full_disk_access")).toBe("granted");
    expect(did).toEqual([]);
    expect(opened).toEqual([]);
  });

  it("Files' folders: the press asks macOS for each, and nothing more once they are allowed", async () => {
    const { ports, did, opened } = mac();

    expect(await askGrant(ports, "folders")).toBe("granted");

    expect(did).toEqual(["ask folders"]);
    expect(opened).toEqual([]);
  });

  it("a folder refused opens Files and Folders in System Settings: macOS never asks twice", async () => {
    const { ports, opened } = mac({ foldersAnswer: "denied" });

    expect(await askGrant(ports, "folders")).toBe("denied");

    expect(opened).toEqual([`${PANE}Privacy_FilesAndFolders`]);
  });

  it("opens the settings page a permission lives on", async () => {
    const { ports, opened } = mac();
    await openGrantSettings(ports, "accessibility");
    await openGrantSettings(ports, "mic");
    await openGrantSettings(ports, "full_disk_access");
    expect(opened).toEqual([
      `${PANE}Privacy_Accessibility`,
      `${PANE}Privacy_Microphone`,
      `${PANE}Privacy_AllFiles`,
    ]);
  });

  it("on Windows a refused microphone opens its privacy settings", async () => {
    const { ports, opened } = mac({ mic: "denied" });
    const windows: GrantPorts = { ...ports, platform: "win32" };
    expect(await askGrant(windows, "mic")).toBe("denied");
    expect(opened).toEqual(["ms-settings:privacy-microphone"]);
  });
});

describe("a permission macOS took away", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const now: GrantStates = {
    mic: "granted",
    accessibility: "prompt",
    input_monitoring: "unknown",
    screen_recording: "prompt",
    meeting_audio: "granted",
    browser_calls: "denied",
    folders: "granted",
    full_disk_access: "granted",
  };

  it("is one allowed before that now reads as not allowed; unknown is never lost", () => {
    expect(lapsed(["mic", "accessibility", "input_monitoring", "browser_calls"], now)).toEqual([
      "accessibility",
      "browser_calls",
    ]);
  });

  it("browser calls: a newly opened browser never asked before is not a lapse, while a revoked granted one is", async () => {
    const { ports, now: macNow } = mac({
      automation: {
        [SYSTEM_EVENTS]: "granted",
        [CHROME]: "granted",
        "com.apple.Safari": "not_asked",
      },
    });
    const withNewBrowser = await readGrantsWithAutomation(ports);
    expect(withNewBrowser.states.browser_calls).toBe("prompt");
    expect(
      lapsedWithAutomation(["browser_calls"], [SYSTEM_EVENTS, CHROME], withNewBrowser),
    ).toEqual([]);
    expect(lapsedWithAutomation(["browser_calls"], undefined, withNewBrowser)).toEqual([]);

    macNow.automation[CHROME] = "not_running";
    const chromeClosed = await readGrantsWithAutomation(ports);
    expect(lapsedWithAutomation(["browser_calls"], [SYSTEM_EVENTS, CHROME], chromeClosed)).toEqual(
      [],
    );

    macNow.automation[CHROME] = "denied";
    const chromeRevoked = await readGrantsWithAutomation(ports);
    expect(lapsedWithAutomation(["browser_calls"], [SYSTEM_EVENTS, CHROME], chromeRevoked)).toEqual(
      ["browser_calls"],
    );

    macNow.automation[CHROME] = "granted";
    macNow.automation[SYSTEM_EVENTS] = "not_asked";
    const systemEventsRevoked = await readGrantsWithAutomation(ports);
    expect(lapsedWithAutomation(["browser_calls"], undefined, systemEventsRevoked)).toEqual([
      "browser_calls",
    ]);
  });

  it("let go (Not now): what is still lost is forgotten, what is allowed now is remembered", () => {
    expect(rememberedAfter(["accessibility", "input_monitoring"], now)).toEqual([
      "input_monitoring",
      "mic",
      "meeting_audio",
      "folders",
      "full_disk_access",
    ]);
  });

  it("never returns macOS system preferences URLs for Linux or non-Mac typing settings", () => {
    expect(micSettingsUrl("linux")).toBeNull();
    expect(soundSettingsUrl("linux")).toBeNull();
    expect(typingSettingsUrl("linux")).toBeNull();
    expect(typingSettingsUrl("win32")).toBeNull();
    expect(micSettingsUrl("darwin")).toContain("x-apple.systempreferences:");
    expect(micSettingsUrl("win32")).toBe("ms-settings:privacy-microphone");
    expect(soundSettingsUrl("win32")).toBe("ms-settings:sound");
    expect(typingSettingsUrl("darwin")).toContain("Privacy_Accessibility");
  });
});
