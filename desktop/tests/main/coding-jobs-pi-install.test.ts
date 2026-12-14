// Pi on this computer is installed at the version cloud_computer/pi/package-lock.json pins,
// deduplicated across concurrent jobs, and cleans up older versions once installed
// (coding-jobs/pi-install.ts).
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import lockfile from "../../../cloud_computer/pi/package-lock.json";
import {
  installedPi,
  installedPiBinary,
  pinnedPiVersion,
} from "../../src/main/coding-jobs/pi-install";
import { resolveAgentBinary } from "../../src/main/coding-jobs/user-tools";

const version = lockfile.packages["node_modules/@mariozechner/pi-coding-agent"].version;

function writeFakePi(dir: string): string {
  const binDir = join(dir, "node_modules", ".bin");
  mkdirSync(binDir, { recursive: true });
  const bin = join(binDir, "pi");
  writeFileSync(bin, "#!/bin/sh\necho fake-pi\n");
  return bin;
}

describe("Pi coding agent install on this computer", () => {
  it("reads the pinned @mariozechner/pi-coding-agent version from the shared lockfile", () => {
    expect(pinnedPiVersion()).toBe(version);
  });

  it("checks synchronously whether the pinned Pi binary is already installed", () => {
    const folder = mkdtempSync(join(tmpdir(), "atlas-pi-sync-"));
    try {
      expect(installedPiBinary(folder)).toBeNull();
      const expected = writeFakePi(join(folder, `pi-${version}`));
      expect(installedPiBinary(folder)).toBe(expected);
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  });

  it("stages package.json and package-lock.json, installs once across concurrent callers, and cleans old versions", async () => {
    const folder = mkdtempSync(join(tmpdir(), "atlas-pi-install-"));
    try {
      writeFakePi(join(folder, "pi-0.50.0"));
      mkdirSync(join(folder, "pi-0.60.0.partial"), { recursive: true });

      let installCalls = 0;
      let releaseInstall!: () => void;
      const gate = new Promise<void>((resolve) => {
        releaseInstall = resolve;
      });
      let stagedPkg = "";
      let stagedLock = "";

      const install = async (into: string) => {
        installCalls += 1;
        expect(into).toBe(join(folder, `pi-${version}.partial`));
        stagedPkg = readFileSync(join(into, "package.json"), "utf8");
        stagedLock = readFileSync(join(into, "package-lock.json"), "utf8");
        await gate;
        writeFakePi(into);
      };

      const first = installedPi({ folder, install });
      const second = installedPi({ folder, install });
      releaseInstall();

      const [binA, binB] = await Promise.all([first, second]);
      const expected = join(folder, `pi-${version}`, "node_modules", ".bin", "pi");
      expect(binA).toBe(expected);
      expect(binB).toBe(expected);
      expect(installCalls).toBe(1);
      expect(stagedPkg).toContain(`"@mariozechner/pi-coding-agent": "${version}"`);
      expect(stagedLock).toContain(`"version": "${version}"`);
      expect(readdirSync(folder)).toEqual([`pi-${version}`]);
      expect(existsSync(expected)).toBe(true);
      expect(installedPiBinary(folder)).toBe(expected);
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  });

  it("cleans up the staging folder when install fails and allows a later retry", async () => {
    const folder = mkdtempSync(join(tmpdir(), "atlas-pi-retry-"));
    try {
      let attempt = 0;
      const install = async (into: string) => {
        attempt += 1;
        if (attempt === 1) throw new Error("npm ci failed");
        writeFakePi(into);
      };

      await expect(installedPi({ folder, install })).rejects.toThrow("npm ci failed");
      expect(existsSync(join(folder, `pi-${version}.partial`))).toBe(false);

      const expected = join(folder, `pi-${version}`, "node_modules", ".bin", "pi");
      await expect(installedPi({ folder, install })).resolves.toBe(expected);
      expect(attempt).toBe(2);
    } finally {
      rmSync(folder, { recursive: true, force: true });
    }
  });

  it("prefers Pi on the user's PATH and falls back to the managed installer when absent", async () => {
    let managedCalls = 0;
    const managedPi = async () => {
      managedCalls += 1;
      return "/managed/pi/node_modules/.bin/pi";
    };
    const openCode = async () => "/managed/opencode";

    const foundOnPath = await resolveAgentBinary(
      async () => ({ code: 0, output: "/usr/local/bin/pi\n" }),
      "/home/dana",
      openCode,
      "pi",
      null,
      managedPi,
    );
    expect(foundOnPath).toBe("/usr/local/bin/pi");
    expect(managedCalls).toBe(0);

    const fellBack = await resolveAgentBinary(
      async () => ({ code: 1, output: "" }),
      "/home/dana",
      openCode,
      "pi",
      null,
      managedPi,
    );
    expect(fellBack).toBe("/managed/pi/node_modules/.bin/pi");
    expect(managedCalls).toBe(1);

    const noInstaller = await resolveAgentBinary(
      async () => ({ code: 1, output: "" }),
      "/home/dana",
      openCode,
      "pi",
      null,
    );
    expect(noInstaller).toBeNull();
  });
});
