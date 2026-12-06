// What this computer is, as the copy needs it: Windows asks for less, and names the keys
// differently, as Linux does; a Mac's keys are the user's choice (`src/shared/keys.ts`); Linux asks
// for nothing; the website (a browser, `web/bridge.ts`) has no keys and asks only for the
// microphone.
import { type ComputerWord, computerWordOf } from "../../shared/computer-word";
import { keyNameFor, pcKeyNames } from "../../shared/keys";

export const onWindows = (): boolean => window.atlas.platform === "win32";

export const onMac = (): boolean => window.atlas.platform === "darwin";

export const onLinux = (): boolean => window.atlas.platform === "linux";

export const onPcKeyboard = (): boolean => pcKeyNames(window.atlas.platform);

export const onTheWeb = (): boolean => window.atlas.platform === "web";

export const asksOnlyTheMic = (): boolean => onWindows() || onTheWeb();

/** What the copy calls this computer: "this Mac", on Windows "this PC", on Linux "this
 * computer". */
export type { ComputerWord };
export const computerWord = (): ComputerWord => computerWordOf(window.atlas.platform);

/** For a Mac app Windows has too (Commands): "this Mac" on a Mac, else "this computer". */
export const thisMacOrComputer = (): string => (onMac() ? "this Mac" : "this computer");

export const showInFolderWord = (): string => (onMac() ? "Show in Finder" : "Show in folder");

/** What the engine's words call this computer (`atlas/files_computer.py`). */
export type DeviceWord = "Mac" | "PC" | "computer";
export const deviceWord = (): DeviceWord => (onWindows() ? "PC" : onLinux() ? "computer" : "Mac");

export const dictateKeyName = (): string =>
  keyNameFor({
    key: window.atlas.keys.now().dictate,
    platform: window.atlas.platform,
  });

export const composeKeyName = (): string =>
  keyNameFor({
    key: window.atlas.keys.now().compose,
    platform: window.atlas.platform,
  });
