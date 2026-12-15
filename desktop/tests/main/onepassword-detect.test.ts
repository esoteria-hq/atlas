// Cross-platform 1Password app and CLI detection tests (macOS, Windows, Linux + off-limits).
import { describe, expect, it } from "vitest";
import { detectOnePassword } from "../../src/main/onepassword/detect";
import { SECRETS } from "../../src/main/mac-files/off-limits";

const OFF_LIMITS_PROBES = [
  ...SECRETS.filter((entry) => /1password/i.test(entry)),
  ".config/1Password",
  ".var/app/com.onepassword",
  "1Password/data",
  "1Password/settings",
  ".sqlite",
];

function assertNeverTouchesOffLimits(paths: readonly string[]) {
  for (const touched of paths) {
    const posix = touched.replaceAll("\\", "/").toLowerCase();
    for (const forbidden of OFF_LIMITS_PROBES) {
      expect(posix).not.toContain(forbidden.toLowerCase());
    }
  }
}

describe("detectOnePassword", () => {
  it("detects macOS app bundle, Info.plist version, and Homebrew op CLI", async () => {
    const checked: string[] = [];
    const read: string[] = [];
    const present = new Set(["/Applications/1Password.app", "/opt/homebrew/bin/op"]);
    const infoPlist = [
      '<?xml version="1.0" encoding="UTF-8"?>',
      "<plist><dict>",
      "<key>CFBundleShortVersionString</key>",
      "<string>8.12.4</string>",
      "</dict></plist>",
    ].join("\n");

    const found = await detectOnePassword({
      platform: "darwin",
      home: "/Users/jordan",
      env: { PATH: "/usr/bin:/bin" },
      exists: (target) => {
        checked.push(target);
        return present.has(target);
      },
      readText: (target) => {
        read.push(target);
        return target === "/Applications/1Password.app/Contents/Info.plist" ? infoPlist : null;
      },
    });

    expect(found).toEqual({
      detected: true,
      platform: "darwin",
      app_version: "8.12.4",
      cli_available: true,
      app_path: "/Applications/1Password.app",
      cli_path: "/opt/homebrew/bin/op",
    });
    assertNeverTouchesOffLimits([...checked, ...read]);
  });

  it("detects ~/Applications/1Password.app on macOS without CLI", async () => {
    const present = new Set(["/Users/jordan/Applications/1Password.app"]);
    const found = await detectOnePassword({
      platform: "darwin",
      home: "/Users/jordan",
      env: {},
      exists: (target) => present.has(target),
      readText: () => null,
    });

    expect(found).toEqual({
      detected: true,
      platform: "darwin",
      app_version: null,
      cli_available: false,
      app_path: "/Users/jordan/Applications/1Password.app",
      cli_path: null,
    });
  });

  it("detects Windows 1Password.exe under LOCALAPPDATA and ProgramFiles plus op.exe", async () => {
    const checked: string[] = [];
    const present = new Set([
      "C:\\Users\\Jordan\\AppData\\Local\\1Password\\app\\8\\1Password.exe",
      "C:\\Program Files\\1Password CLI\\op.exe",
    ]);

    const found = await detectOnePassword({
      platform: "win32",
      home: "C:\\Users\\Jordan",
      env: {
        LOCALAPPDATA: "C:\\Users\\Jordan\\AppData\\Local",
        ProgramFiles: "C:\\Program Files",
        PATH: "C:\\Windows\\System32",
      },
      exists: (target) => {
        checked.push(target);
        return present.has(target);
      },
      readText: () => {
        throw new Error("should not read arbitrary files on Windows");
      },
    });

    expect(found).toEqual({
      detected: true,
      platform: "win32",
      app_version: null,
      cli_available: true,
      app_path: "C:\\Users\\Jordan\\AppData\\Local\\1Password\\app\\8\\1Password.exe",
      cli_path: "C:\\Program Files\\1Password CLI\\op.exe",
    });
    assertNeverTouchesOffLimits(checked);
  });

  it("detects Windows fallback under ProgramFiles when LOCALAPPDATA has no install", async () => {
    const present = new Set(["C:\\Program Files\\1Password\\1Password.exe"]);
    const found = await detectOnePassword({
      platform: "win32",
      home: "C:\\Users\\Jordan",
      env: { ProgramFiles: "C:\\Program Files" },
      exists: (target) => present.has(target),
      readText: () => null,
    });

    expect(found).toEqual({
      detected: true,
      platform: "win32",
      app_version: null,
      cli_available: false,
      app_path: "C:\\Program Files\\1Password\\1Password.exe",
      cli_path: null,
    });
  });

  it.each([
    "/opt/1Password/1password",
    "/usr/bin/1password",
    "/var/lib/flatpak/app/com.onepassword.OnePassword",
    "/snap/bin/1password",
  ])("detects Linux 1Password at %s", async (linuxPath) => {
    const checked: string[] = [];
    const present = new Set([linuxPath, "/usr/bin/op"]);

    const found = await detectOnePassword({
      platform: "linux",
      home: "/home/jordan",
      env: { PATH: "/usr/local/bin:/usr/bin" },
      exists: (target) => {
        checked.push(target);
        return present.has(target);
      },
      readText: () => null,
    });

    expect(found).toEqual({
      detected: true,
      platform: "linux",
      app_version: null,
      cli_available: true,
      app_path: linuxPath,
      cli_path: "/usr/bin/op",
    });
    assertNeverTouchesOffLimits(checked);
  });

  it("never crashes on EACCES or ENOENT and returns undetected when absent", async () => {
    const found = await detectOnePassword({
      platform: "linux",
      home: "/home/jordan",
      env: { PATH: "/usr/bin" },
      exists: (target) => {
        if (target === "/opt/1Password/1password") {
          throw Object.assign(new Error("permission denied"), { code: "EACCES" });
        }
        throw Object.assign(new Error("no such file"), { code: "ENOENT" });
      },
      readText: () => {
        throw Object.assign(new Error("permission denied"), { code: "EACCES" });
      },
    });

    expect(found).toEqual({
      detected: false,
      platform: "linux",
      app_version: null,
      cli_available: false,
      app_path: null,
      cli_path: null,
    });
  });

  it("skips any off-limits vault, SQLite, or config paths even if overridden", async () => {
    const probed: string[] = [];
    const found = await detectOnePassword({
      platform: "darwin",
      home: "/Users/jordan",
      appCandidates: [
        "/Users/jordan/Library/Application Support/1Password/1password.sqlite",
        "/Users/jordan/Library/Group Containers/2BUA8C4S2C.com.1password/data",
        "/home/jordan/.config/1Password/settings/settings.json",
        "/Applications/1Password.app",
      ],
      cliCandidates: ["/Users/jordan/.config/1Password/op"],
      exists: (target) => {
        probed.push(target);
        return target === "/Applications/1Password.app";
      },
      readText: () => null,
    });

    expect(found.detected).toBe(true);
    expect(probed).toEqual(["/Applications/1Password.app"]);
    assertNeverTouchesOffLimits(probed);
  });
});
