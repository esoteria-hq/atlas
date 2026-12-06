// What this computer is, as the copy needs it: Windows asks for less, and names the keys
// differently, as Linux does; a Mac's keys are the user's choice (`src/shared/keys.ts`); Linux asks
// for nothing; the website (a browser, `web/bridge.ts`) has no keys and asks only for the
// microphone.
import { type ComputerWord, computerWordOf } from "../../shared/computer-word";
import { keyNameFor, pcKeyNames } from "../../shared/keys";

export const onWindows = (): boolean => window.atlas.platform === "win32";

/** A Mac, where macOS's own permissions gate the apps on it. */
export const onMac = (): boolean => window.atlas.platform === "darwin";

/** Linux, which has no helper, so no permission to ask for. */
export const onLinux = (): boolean => window.atlas.platform === "linux";

/** Windows and Linux, whose keyboards print Ctrl where a Mac's print ⌘ (`pcKeyNames`). */
export const onPcKeyboard = (): boolean => pcKeyNames(window.atlas.platform);

/** Atlas in a browser: the website. */
export const onTheWeb = (): boolean => window.atlas.platform === "web";

/** Windows and the website ask only for the microphone. */
export const asksOnlyTheMic = (): boolean => onWindows() || onTheWeb();

/** What the copy calls this computer: "this Mac", on Windows "this PC", on Linux "this
 * computer". */
export type { ComputerWord };
export const computerWord = (): ComputerWord => computerWordOf(window.atlas.platform);

/** What the copy calls this computer where a Mac's app is Windows' too (Commands): "this Mac" on a
 * Mac, "this computer" elsewhere. */
export const thisMacOrComputer = (): string => (onMac() ? "this Mac" : "this computer");

/** The key that shows a file on this computer selected in its folder: Finder's own name on a
 * Mac. */
export const showInFolderWord = (): string => (onMac() ? "Show in Finder" : "Show in folder");

/** What the copy calls this computer where the engine's words name it too (a file Atlas read on
 * it, `atlas/files_computer.py`): a PC on Windows, a computer on Linux, else a Mac. */
export type DeviceWord = "Mac" | "PC" | "computer";
export const deviceWord = (): DeviceWord => (onWindows() ? "PC" : onLinux() ? "computer" : "Mac");

/** The key the rep holds to dictate into any app. */
export const dictateKeyName = (): string =>
  keyNameFor({
    key: window.atlas.keys.now().dictate,
    platform: window.atlas.platform,
  });

/** The key the rep presses to ask Atlas about what is in front (Alt+Space opens every window's
 * menu on Windows). */
export const composeKeyName = (): string =>
  keyNameFor({
    key: window.atlas.keys.now().compose,
    platform: window.atlas.platform,
  });
