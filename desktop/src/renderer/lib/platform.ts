// What this computer is, as the copy needs it: Windows asks for less, and names the keys
// differently; a Mac's keys are the rep's choice (`src/shared/keys.ts`); the website (a browser,
// `web/bridge.ts`) has no keys and asks only for the microphone.
import { keyNameFor } from "../../shared/keys";

export const onWindows = (): boolean => window.atlas.platform === "win32";

/** A Mac, where macOS's own permissions gate the apps on it. */
export const onMac = (): boolean => window.atlas.platform === "darwin";

/** Atlas in a browser: the website. */
export const onTheWeb = (): boolean => window.atlas.platform === "web";

/** A shortcut of the command key and `key` as this computer's keyboard names it: ⌘K on a Mac,
 * Ctrl+K on a PC. */
export const shortcutName = (key: string): string => (onWindows() ? `Ctrl+${key}` : `⌘${key}`);

/** Windows and the website ask only for the microphone. */
export const asksOnlyTheMic = (): boolean => onWindows() || onTheWeb();

/** What the copy calls this computer: "this Mac", or on Windows "this PC". */
export type ComputerWord = "Mac" | "PC";
export const computerWord = (): ComputerWord => (onWindows() ? "PC" : "Mac");

/** The key the rep holds to dictate into any app. */
export const dictateKeyName = (): string =>
  keyNameFor({ key: window.atlas.keys.now().dictate, platform: window.atlas.platform });

/** The key the rep presses to ask Atlas about what is in front (Alt+Space opens every window's
 * menu on Windows). */
export const composeKeyName = (): string =>
  keyNameFor({ key: window.atlas.keys.now().compose, platform: window.atlas.platform });
