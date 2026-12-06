// Developer mode on a team member's install.
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const SCRIPT = resolve(__dirname, "../../../scripts/desktop-developer-mode");
const folder = () => mkdtempSync(join(tmpdir(), "atlas-developer-"));

/** Where Electron keeps an installed Atlas's user data, the app being named atlas-desktop. */
let userData = "";
vi.mock("electron", () => ({
  app: { isPackaged: true, getPath: () => userData },
  ipcMain: { on: () => undefined },
}));

/** bash, which a PC has as Git Bash: Git's own, beside the git on PATH, rather than whatever else
 * answers to `bash` there (WSL's). */
function bash(): string {
  if (process.platform !== "win32") return "bash";
  const core = execFileSync("git", ["--exec-path"], { encoding: "utf8" }).trim();
  return join(core, "..", "..", "..", "bin", "bash.exe");
}

/** Runs the script as a team member would, with only `env` set besides PATH. */
function run(env: Record<string, string>, ...args: string[]): string {
  return execFileSync(bash(), [SCRIPT, ...args], {
    env: { PATH: process.env["PATH"] ?? "", ...env },
    encoding: "utf8",
  });
}

describe("the developer file", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("is written into the test profile's app data when ATLAS_HOME names one, and taken away", async () => {
    vi.stubEnv("ATLAS_DEVELOPER", "");
    const home = folder();
    userData = join(home, "desktop-data");
    const { isDeveloper } = await import("../../src/main/developer");
    expect(isDeveloper()).toBe(false);

    expect(run({ HOME: folder(), ATLAS_HOME: home }, "on")).toContain(
      "Developer mode is on for this computer's Atlas",
    );
    expect(existsSync(join(userData, "developer"))).toBe(true);
    expect(isDeveloper()).toBe(true);

    run({ HOME: folder(), ATLAS_HOME: home }, "off");
    expect(existsSync(join(userData, "developer"))).toBe(false);
    expect(isDeveloper()).toBe(false);
  });

  it("ATLAS_DEVELOPER=0 turns it off even with the developer file, as a rep sees the app", async () => {
    const home = folder();
    userData = join(home, "desktop-data");
    run({ HOME: folder(), ATLAS_HOME: home }, "on");
    vi.stubEnv("ATLAS_DEVELOPER", "0");
    const { isDeveloper } = await import("../../src/main/developer");
    expect(isDeveloper()).toBe(false);
  });

  it("is never turned on for an installed Atlas by ATLAS_DEVELOPER=1: only the developer file does", async () => {
    userData = join(folder(), "desktop-data");
    vi.stubEnv("ATLAS_DEVELOPER", "1");
    const { isDeveloper } = await import("../../src/main/developer");
    expect(isDeveloper()).toBe(false);
  });

  it("goes in the installed app's own folder for this computer otherwise", () => {
    const home = folder();
    const appData = join(home, "AppData", "Roaming");
    const expected =
      process.platform === "darwin"
        ? join(home, "Library", "Application Support", "atlas-desktop")
        : process.platform === "win32"
          ? join(appData, "atlas-desktop")
          : join(home, ".config", "atlas-desktop");
    const env = { HOME: home, APPDATA: appData };
    run(env, "on");
    expect(existsSync(join(expected, "developer"))).toBe(true);
    expect(run(env, "status")).toContain("on");
    run(env, "off");
    expect(existsSync(join(expected, "developer"))).toBe(false);
    expect(run(env, "status")).toContain("off");
  });

  it("refuses anything but on, off or status", () => {
    expect(() => run({ HOME: folder() }, "maybe")).toThrow();
  });
});
