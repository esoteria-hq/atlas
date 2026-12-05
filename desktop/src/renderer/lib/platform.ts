// What this computer is, as the copy needs it.
import { keyNameFor, pcKeyNames } from "../../shared/keys";

export const onWindows = (): boolean => window.atlas.platform === "win32";

export const onMac = (): boolean => window.atlas.platform === "darwin";

export const onLinux = (): boolean => window.atlas.platform === "linux";

export const onPcKeyboard = (): boolean => pcKeyNames(window.atlas.platform);

export const onTheWeb = (): boolean => window.atlas.platform === "web";

export const asksOnlyTheMic = (): boolean => onWindows() || onTheWeb();

export type ComputerWord = "Mac" | "PC" | "computer";
export const computerWord = (): ComputerWord =>
  onWindows() ? "PC" : onLinux() ? "computer" : "Mac";

/** For a Mac app Windows has too (Commands): "this Mac" on a Mac, else "this computer". */
export const thisMacOrComputer = (): string => (onMac() ? "this Mac" : "this computer");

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
