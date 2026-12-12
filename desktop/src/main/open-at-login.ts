// Open at login: an installed Atlas switches it on once, at its first start, and never again, so a
// user who turned it off stays off; a start at login opens no window.
import { existsSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { readOpenAtLoginSet, writeOpenAtLoginSet } from "./desktop-state";
import { openAtLoginEdge } from "../preload/edges/open-at-login";
import { answer } from "./answer";
import { ownAppImage } from "./appimage";

/** What Windows and Linux start Atlas with at login, so a login start opens without a window. */
export const OPENED_AT_LOGIN = "--opened-at-login";

const LINUX_AUTOSTART_NAME = "ai.esoteria.atlas.desktop";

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
  openedAtLogin(): boolean;
}

function defaultAutostartDir(): string {
  const config = process.env["XDG_CONFIG_HOME"] || join(homedir(), ".config");
  return join(config, "autostart");
}

function linuxDesktopEntry(execPath: string): string {
  const escaped = execPath.replaceAll("\\", "\\\\").replaceAll('"', '\\"');
  return [
    "[Desktop Entry]",
    "Type=Application",
    "Name=Atlas",
    `Exec="${escaped}" ${OPENED_AT_LOGIN}`,
    "X-GNOME-Autostart-enabled=true",
    "",
  ].join("\n");
}

export function openAtLogin(ports: {
  items: LoginItems;
  platform: NodeJS.Platform;
  /** A packaged Atlas outside a test profile: the one the computer should start. */
  installed: boolean;
  argv: readonly string[];
  statePath?: string;
  autostartDir?: string;
  execPath?: string;
}): OpenAtLogin {
  const { items, platform, installed, argv, statePath } = ports;
  // Windows compares the registered arguments when it reads, so both sides pass the mark.
  const args = platform === "win32" ? { args: [OPENED_AT_LOGIN] } : {};
  const autostartFile = () =>
    join(ports.autostartDir ?? defaultAutostartDir(), LINUX_AUTOSTART_NAME);
  const read = () => {
    if (!installed) return null;
    if (platform === "linux") return existsSync(autostartFile());
    return items.getLoginItemSettings(args).openAtLogin;
  };
  const set = (on: boolean) => {
    if (!installed) return null;
    if (platform === "linux") {
      const entry = autostartFile();
      if (on) {
        mkdirSync(ports.autostartDir ?? defaultAutostartDir(), { recursive: true });
        const execPath =
          ports.execPath ?? ownAppImage(process.env, process.execPath) ?? process.execPath;
        writeFileSync(entry, linuxDesktopEntry(execPath), "utf8");
      } else {
        rmSync(entry, { force: true });
      }
      return read();
    }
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
      if (platform === "win32" || platform === "linux") return argv.includes(OPENED_AT_LOGIN);
      return platform === "darwin" && items.getLoginItemSettings().wasOpenedAtLogin;
    },
  };
}

export function answerOpenAtLogin(login: OpenAtLogin): void {
  answer(openAtLoginEdge, {
    read: () => login.read(),
    set: (_event, on: unknown) => login.set(on === true),
  });
}
