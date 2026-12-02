// Open at login (main/open-at-login.ts) over a fake of the system's login items: on by default
// once, so a user who turned it off stays off; the Settings switch; and whether this start came
// from the user signing in to the computer, when Atlas opens without its window.
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { OPENED_AT_LOGIN, openAtLogin, type LoginItems } from "../../src/main/open-at-login";

type Settings = { openAtLogin?: boolean; args?: string[] };

/** The system's record of login items, as Electron's `app` reads and writes it. */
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
  it("is switched on at the first start of an installed Atlas", () => {
    const system = fakeSystem();
    made(system).setDefaultOnce();
    expect(system.isOn()).toBe(true);
  });

  it("is never switched on again once the user turned it off", () => {
    const system = fakeSystem();
    const path = statePath();
    made(system, { path }).setDefaultOnce();
    made(system, { path }).set(false);
    made(system, { path }).setDefaultOnce();
    expect(system.isOn()).toBe(false);
  });

  it("leaves the computer's login items alone in development or a test profile", () => {
    const system = fakeSystem();
    const login = made(system, { installed: false });
    login.setDefaultOnce();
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

  it("on Windows registers a mark, so a start at login can be told from the user's own", () => {
    const system = fakeSystem();
    const login = made(system, { platform: "win32" });
    login.setDefaultOnce();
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

  it("a start in development never counts as one at login", () => {
    expect(made(fakeSystem(true), { installed: false }).openedAtLogin()).toBe(false);
  });
});
