// The permissions Atlas asks for (old Atlas apps/desktop/src/main/permissions.ts and
// grant-lapse.ts): read and asked through macOS and the helper, the settings each one lives in,
// an older Atlas's switch cleared so the user only has to switch Atlas on, and noticing one macOS
// took away since it was allowed.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  askGrant,
  type ClearableGrant,
  type GrantPorts,
  type GrantState,
  type GrantStates,
  lapsed,
  openGrantSettings,
  readGrants,
  rememberedAfter,
} from "../../src/main/grants";
import type { HelperAccess } from "../../src/main/helper";
import { grantsFrom } from "../../src/main/helper/commands";

vi.mock("electron", () => ({ app: { isPackaged: false, getAppPath: () => "" } }));

const PANE = "x-apple.systempreferences:com.apple.preference.security?";
const SYSTEM_EVENTS = "com.apple.systemevents";
const CHROME = "com.google.Chrome";

/** What this pretend Mac says; each test changes what it needs. */
interface MacNow {
  mic: string;
  accessibility: boolean;
  input_monitoring: boolean;
  screen_recording: boolean;
  meeting_audio: HelperAccess;
  automation: Record<string, HelperAccess>;
  fullDisk: "granted" | "prompt" | "unknown";
  /** Files' folders as one permission, and what the user answers macOS's prompts with. */
  folders: GrantState;
  foldersAnswer: GrantState;
}

/** A Mac answering from `now`, recording what main did to it, in order. A read comes from a helper
 * started for it, so it says `now`; the running helper keeps what it read when it started
 * (AXIsProcessTrusted's cache), so its own answers stay that first read. */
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
  // Each app whose Automation a read asked macOS for: the slow part of a read.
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
      // What was open when the wait began: System Settings must not be, yet.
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

/** Every row but calls in the browser, the one that reads other apps' Automation. */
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

  // Live 2026-11-07 every read took about 3 s, so Settings › This Mac and onboarding's rows
  // waited: each read asked macOS for the browsers' Automation, which only calls in the browser
  // shows.
  it("a read of the other rows asks for no app's Automation", async () => {
    const { ports, automationRead } = mac({
      accessibility: true,
      automation: { [SYSTEM_EVENTS]: "granted", [CHROME]: "granted" },
    });

    const read = await readGrants(ports, NOT_BROWSER_CALLS);

    expect(automationRead).toEqual([]);
    expect(read.accessibility).toBe("granted");
    expect(read.meeting_audio).toBe("prompt");
    // Not read, so it says nothing it doesn't know.
    expect(read.browser_calls).toBe("unknown");
  });

  it("calls in the browser read System Events' and the browsers' Automation", async () => {
    const { ports, automationRead } = mac({
      automation: { [SYSTEM_EVENTS]: "granted", [CHROME]: "granted" },
    });

    expect((await readGrants(ports, ["browser_calls"])).browser_calls).toBe("granted");
    expect(automationRead).toEqual(expect.arrayContaining([SYSTEM_EVENTS, CHROME]));
  });

  // Live 2026-11-06 Accessibility was switched on and the row stayed off until Atlas reopened:
  // the running helper's AXIsProcessTrusted kept its first answer (as AltTab's
  // SystemPermissions.swift notes of the cache).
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

  // macOS shows its prompt only to an app never asked (VoiceInk's OnboardingPermissionController
  // and Screenpipe ask only then, and open Settings otherwise).
  it("a refused microphone opens its page in System Settings instead of asking again", async () => {
    const { ports, did, opened } = mac({ mic: "denied" });
    expect(await askGrant(ports, "mic")).toBe("denied");
    expect(did).toEqual([]);
    expect(opened).toEqual([`${PANE}Privacy_Microphone`]);
  });

  // Live 2026-10-22 an older Atlas's switch sat on in System Settings while this Atlas read off,
  // and the user had to press −, then +, to get it working.
  // macOS's prompt only lists Atlas and offers its own Open System Settings, often behind the
  // window: the page opens at once, so one press lands the user on the switch (user, 2026-11-07).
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

  // macOS's Screen Recording prompt held the helper ~20 s and the press ended with no page
  // (live 2026-11-07): Turn on never waits on the prompt.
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

  // A switch read on in System Settings and off here, and the user had to remove Atlas with −
  // and add it with + by hand (2026-10-22, again 2026-11-13): each Turn on that finds the switch
  // off clears Atlas's entry first. Reads are fresh, so one really on is never cleared.
  it("a later Turn on still off clears the switch again, asks again and opens its page", async () => {
    const { ports, did, opened } = mac();
    await askGrant(ports, "accessibility");
    did.length = 0;
    opened.length = 0;

    expect(await askGrant(ports, "accessibility")).toBe("prompt");

    expect(did).toEqual(["clear accessibility", "prompt accessibility"]);
    expect(opened).toEqual([`${PANE}Privacy_Accessibility`]);
  });

  // System Settings opened at once loaded its list before macOS had put Atlas back in it, and the
  // user found no Atlas to switch on (2026-11-13, Screen Recording).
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

  // A slow read (Chrome's Automation, live 2026-11-07) left the switch unknown and the press opened
  // nothing: Turn on shows only while the switch isn't on, so its page opens.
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
    // Its reads wait on no other app's Automation.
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

  it("let go (Not now): what is still lost is forgotten, what is allowed now is remembered", () => {
    expect(rememberedAfter(["accessibility", "input_monitoring"], now)).toEqual([
      "input_monitoring",
      "mic",
      "meeting_audio",
      "folders",
      "full_disk_access",
    ]);
  });
});
