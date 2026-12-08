// Open at login (main/open-at-login.ts) over a fake of the system's login items: on by default
// once, so a user who turned it off stays off; the Settings switch; and whether this start came
// from the user signing in to the computer, when Atlas opens without its window.
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it } from "vitest";
import { OPENED_AT_LOGIN, openAtLogin, type LoginItems } from "../../src/main/open-at-login";
import { hold } from "./held-file";

type Settings = { openAtLogin?: boolean; args?: string[] };

function fakeSystem(wasOpenedAtLogin = false) {
  const writes: Settings[] = [];
  let on = false;
  let args: string[] = [];
  const items: LoginItems = {
    getLoginItemSettings: (options?: { args?: string[] }) => ({
      // Windows matches the registered arguments; a Mac has none.
      openAtLogin: on && JSON.stringify(options?.args ?? []) === JSON.stringify(args),
      wasOpenedAtLogin,
    }),
    setLoginItemSettings: (settings: Settings) => {
      writes.push(settings);
      on = settings.openAtLogin === true;
      args = settings.args ?? [];
    },
  };
  return { items, writes, isOn: () => on };
}

const statePath = () =>
  join(mkdtempSync(join(tmpdir(), "atlas-login-")), ".atlas", "desktop-state.json");

function made(
  system: ReturnType<typeof fakeSystem>,
  options: { platform?: NodeJS.Platform; installed?: boolean; argv?: string[]; path?: string } = {},
) {
  return openAtLogin({
    items: system.items,
    platform: options.platform ?? "darwin",
    installed: options.installed ?? true,
    argv: options.argv ?? [],
    statePath: options.path ?? statePath(),
  });
}

describe("open at login", () => {
  it("is switched on at the first start of an installed Atlas", async () => {
    const system = fakeSystem();
    await made(system).setDefaultOnce();
    expect(system.isOn()).toBe(true);
  });

  it("is never switched on again once the user turned it off", async () => {
    const system = fakeSystem();
    const path = statePath();
    await made(system, { path }).setDefaultOnce();
    made(system, { path }).set(false);
    await made(system, { path }).setDefaultOnce();
    expect(system.isOn()).toBe(false);
  });

  it("leaves the computer's login items alone in development or a test profile", async () => {
    const system = fakeSystem();
    const login = made(system, { installed: false });
    await login.setDefaultOnce();
    expect(login.read()).toBeNull();
    expect(login.set(true)).toBeNull();
    expect(system.writes).toEqual([]);
  });

  it("the Settings switch reads and turns it on and off", () => {
    const system = fakeSystem();
    const login = made(system);
    expect(login.read()).toBe(false);
    expect(login.set(true)).toBe(true);
    expect(login.read()).toBe(true);
    expect(login.set(false)).toBe(false);
    expect(system.isOn()).toBe(false);
  });

  it("on Windows registers a mark, so a start at login can be told from the user's own", async () => {
    const system = fakeSystem();
    const login = made(system, { platform: "win32" });
    await login.setDefaultOnce();
    expect(system.writes).toEqual([{ openAtLogin: true, args: [OPENED_AT_LOGIN] }]);
    expect(login.read()).toBe(true);
    expect(made(system, { platform: "win32", argv: ["Atlas.exe"] }).openedAtLogin()).toBe(false);
    expect(
      made(system, { platform: "win32", argv: ["Atlas.exe", OPENED_AT_LOGIN] }).openedAtLogin(),
    ).toBe(true);
  });

  it("on a Mac asks the system whether this start came from signing in", () => {
    expect(made(fakeSystem(true)).openedAtLogin()).toBe(true);
    expect(made(fakeSystem(false)).openedAtLogin()).toBe(false);
  });

  it("on Linux writes and removes an XDG autostart desktop file", async () => {
    const autostartDir = mkdtempSync(join(tmpdir(), "atlas-autostart-"));
    const system = fakeSystem();
    const login = openAtLogin({
      items: system.items,
      platform: "linux",
      installed: true,
      argv: ["/home/ada/Applications/Atlas.AppImage"],
      statePath: statePath(),
      autostartDir,
      execPath: "/home/ada/Applications/Atlas.AppImage",
    });

    expect(login.read()).toBe(false);
    await login.setDefaultOnce();
    const entry = join(autostartDir, "ai.esoteria.atlas.desktop");
    expect(login.read()).toBe(true);
    expect(existsSync(entry)).toBe(true);
    expect(readFileSync(entry, "utf8")).toContain(
      `Exec="/home/ada/Applications/Atlas.AppImage" ${OPENED_AT_LOGIN}`,
    );

    expect(login.set(false)).toBe(false);
    expect(existsSync(entry)).toBe(false);
    expect(
      openAtLogin({
        items: system.items,
        platform: "linux",
        installed: true,
        argv: ["/home/ada/Applications/Atlas.AppImage", OPENED_AT_LOGIN],
        statePath: statePath(),
        autostartDir,
        execPath: "/home/ada/Applications/Atlas.AppImage",
      }).openedAtLogin(),
    ).toBe(true);
  });

  it("a start in development never counts as one at login", () => {
    expect(made(fakeSystem(true), { installed: false }).openedAtLogin()).toBe(false);
  });

  // The same fault as PR #109's left for later: a relaunch while another program held the file
  // read "never set" and switched open at login back on for a user who had turned it off.
  it.runIf(process.platform === "win32")(
    "a start while another program holds the file waits for it, and leaves off what the user turned off",
    async () => {
      const path = statePath();
      mkdirSync(dirname(path), { recursive: true });
      writeFileSync(path, JSON.stringify({ open_at_login_set: true }));
      const { done } = await hold(path, 1_000);
      const system = fakeSystem();
      const once = made(system, { path }).setDefaultOnce();
      await new Promise((resolve) => setTimeout(resolve, 500));
      expect(system.writes).toEqual([]);

      await done;
      await once;
      expect(system.writes).toEqual([]);
    },
  );
});
