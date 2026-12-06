// Open at login: Atlas starts when the user signs in to this computer, so the device line (the
// Mac's apps, Files, commands and route) and meeting detection run before anyone opens Atlas.
// An installed Atlas switches it on once, at its first start, and never again, so a user who
// turned it off (Settings, or the system's own Login Items) stays off. A start at login opens no
// window: Atlas waits in the menu bar or tray. Development and a test profile leave the computer's
// login items alone.
import { readOpenAtLoginSet, writeOpenAtLoginSet } from "./desktop-state";
import { openAtLoginEdge } from "../preload/edges/open-at-login";
import { answer } from "./answer";

/** What Windows starts Atlas with at login, the only way a start there can be told apart. */
export const OPENED_AT_LOGIN = "--opened-at-login";

/** The system's login items, as Electron's `app` reads and writes them. */
export interface LoginItems {
  getLoginItemSettings(options?: { args?: string[] }): {
    openAtLogin: boolean;
    wasOpenedAtLogin: boolean;
  };
  setLoginItemSettings(settings: { openAtLogin: boolean; args?: string[] }): void;
}

export interface OpenAtLogin {
  /** Switches it on, the first time an installed Atlas starts here; after that, never. */
  setDefaultOnce(): Promise<void>;
  /** Whether Atlas opens at login; null where it can't (development, a test profile). */
  read(): boolean | null;
  /** Turns it on or off: what it is now, or null where it can't. */
  set(on: boolean): boolean | null;
  /** Whether this start came from the user signing in to the computer. */
  openedAtLogin(): boolean;
}

export function openAtLogin(ports: {
  items: LoginItems;
  platform: NodeJS.Platform;
  /** A packaged Atlas outside a test profile: the one the computer should start. */
  installed: boolean;
  argv: readonly string[];
  statePath?: string;
}): OpenAtLogin {
  const { items, platform, installed, argv, statePath } = ports;
  // Windows compares the registered arguments when it reads, so both sides pass the mark.
  const args = platform === "win32" ? { args: [OPENED_AT_LOGIN] } : {};
  const read = () => (installed ? items.getLoginItemSettings(args).openAtLogin : null);
  const set = (on: boolean) => {
    if (!installed) return null;
    items.setLoginItemSettings({ openAtLogin: on, ...args });
    return read();
  };
  return {
    setDefaultOnce: async () => {
      if (!installed || (await readOpenAtLoginSet(statePath))) return;
      set(true);
      writeOpenAtLoginSet(statePath);
    },
    read,
    set,
    openedAtLogin: () => {
      if (!installed) return false;
      if (platform === "win32") return argv.includes(OPENED_AT_LOGIN);
      return platform === "darwin" && items.getLoginItemSettings().wasOpenedAtLogin;
    },
  };
}

/** window.atlas.openAtLogin (preload/edges/open-at-login.ts). */
export function answerOpenAtLogin(login: OpenAtLogin): void {
  answer(openAtLoginEdge, {
    read: () => login.read(),
    set: (_event, on: unknown) => login.set(on === true),
  });
}
