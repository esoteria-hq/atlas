// Atlas's coding agent on this Mac is installed at the version the cloud computer's lockfile pins,
// checked against it, and keeps only that version's download once a new desktop release moves the
// pin (coding-jobs/opencode-install.ts).
import { existsSync, mkdirSync, mkdtempSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import lockfile from "../../../cloud_computer/coding_agent/package-lock.json";
import { installedOpenCode, pinned } from "../../src/main/coding-jobs/opencode-install";

const version = lockfile.packages["node_modules/@opencode/cli"].version;

function unpacked(folder: string, name: string): string {
  const bin = join(folder, name, "package", "bin");
  mkdirSync(bin, { recursive: true });
  writeFileSync(join(bin, "opencode"), "#!/bin/sh\n");
  return join(bin, "opencode");
}

const neverFetched = {
  arch: "arm64",
  fetch: async (): Promise<Uint8Array> => {
    throw new Error("never fetched");
  },
  untar: async (): Promise<void> => {
    throw new Error("never unpacked");
  },
};

describe("Atlas's coding agent's install on this Mac", () => {
  it("takes this Mac's build of the OpenCode the cloud computer's lockfile pins", () => {
    for (const arch of ["arm64", "x64"]) {
      expect(pinned(arch)).toEqual({
        version,
        resolved: `https://registry.npmjs.org/@opencode/cli-darwin-${arch}/-/cli-darwin-${arch}-${version}.tgz`,
        integrity: expect.stringMatching(/^sha512-/),
      });
    }
  });

  it("refuses a download that doesn't match the lockfile's checksum", async () => {
    const installing = installedOpenCode({
      ...neverFetched,
      folder: "/nonexistent/atlas-coding-agent",
      fetch: async () => new TextEncoder().encode("not OpenCode"),
    });

    await expect(installing).rejects.toThrow(/didn't match its checksum/);
  });

  it("deletes every other version's download once the pinned one is in place", async () => {
    const folder = mkdtempSync(join(tmpdir(), "atlas-coding-agent-"));
    const binary = unpacked(folder, `opencode-${version}`);
    unpacked(folder, "opencode-1.19.5");
    unpacked(folder, "opencode-0.0.0-dev-1216");
    writeFileSync(join(folder, "opencode-2.0.0.tgz"), "an interrupted download");
    mkdirSync(join(folder, "opencode-2.0.0.partial"));

    await expect(installedOpenCode({ ...neverFetched, folder })).resolves.toBe(binary);

    expect(readdirSync(folder)).toEqual([`opencode-${version}`]);
    expect(existsSync(binary)).toBe(true);
  });
});
