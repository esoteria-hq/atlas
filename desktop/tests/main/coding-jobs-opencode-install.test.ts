// Atlas's coding agent on this computer is installed as the build for its system, processor and C
// library at the version the cloud computer's lockfile pins, checked against it, and keeps only
// that version's download once a new desktop release moves the pin
// (coding-jobs/opencode-install.ts).
import { existsSync, mkdirSync, mkdtempSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import lockfile from "../../../cloud_computer/coding_agent/package-lock.json";
import {
  installedOpenCode,
  type Machine,
  pinned,
  thisMachine,
} from "../../src/main/coding-jobs/opencode-install";

const version = lockfile.packages["node_modules/@opencode/cli"].version;

function unpacked(folder: string, name: string): string {
  const bin = join(folder, name, "package", "bin");
  mkdirSync(bin, { recursive: true });
  writeFileSync(join(bin, "opencode"), "#!/bin/sh\n");
  return join(bin, "opencode");
}

const neverFetched = {
  machine: { platform: "darwin", arch: "arm64", musl: false, avx2: true } satisfies Machine,
  fetch: async (): Promise<Response> => {
    throw new Error("never fetched");
  },
  untar: async (): Promise<void> => {
    throw new Error("never unpacked");
  },
};

const npm = (name: string) =>
  `https://registry.npmjs.org/@opencode/${name}/-/${name}-${version}.tgz`;

describe("Atlas's coding agent's install on this computer", () => {
  it("takes this computer's build of the OpenCode the cloud computer's lockfile pins", () => {
    const builds: [Machine, string][] = [
      [{ platform: "darwin", arch: "arm64", musl: false, avx2: true }, "cli-darwin-arm64"],
      [{ platform: "darwin", arch: "x64", musl: false, avx2: true }, "cli-darwin-x64"],
      [{ platform: "linux", arch: "x64", musl: false, avx2: true }, "cli-linux-x64"],
      [{ platform: "linux", arch: "arm64", musl: false, avx2: true }, "cli-linux-arm64"],
      [{ platform: "linux", arch: "x64", musl: true, avx2: true }, "cli-linux-x64-musl"],
      [{ platform: "linux", arch: "arm64", musl: true, avx2: true }, "cli-linux-arm64-musl"],
      [{ platform: "linux", arch: "x64", musl: false, avx2: false }, "cli-linux-x64-baseline"],
      [{ platform: "linux", arch: "x64", musl: true, avx2: false }, "cli-linux-x64-baseline-musl"],
    ];
    for (const [machine, name] of builds) {
      expect(pinned(machine), name).toEqual({
        version,
        resolved: npm(name),
        integrity: expect.stringMatching(/^sha512-/),
      });
    }
  });

  // Coding jobs run on a Mac and Linux, not yet on Windows.
  it.skipIf(process.platform === "win32")("has a build for this computer", () => {
    expect(() => pinned(thisMachine())).not.toThrow();
  });

  it("names the computer, never a Mac, where it has no build", () => {
    expect(() => pinned({ platform: "linux", arch: "ia32", musl: false, avx2: true })).toThrow(
      "Atlas's coding agent has no build for this computer (linux ia32).",
    );
  });

  it("refuses a download that doesn't match the lockfile's checksum", async () => {
    const installing = installedOpenCode({
      ...neverFetched,
      folder: "/nonexistent/atlas-coding-agent",
      fetch: async () => new Response("not OpenCode"),
    });

    await expect(installing).rejects.toThrow(/didn't match its checksum/);
  });

  describe("when the network drops mid-download", () => {
    afterEach(() => {
      vi.useRealTimers();
    });

    /** A download that fails `failures` times as a network change fails it, then brings a file
     * that isn't OpenCode. */
    const flaky = (failures: number) => {
      const asked = { times: 0 };
      const fetch = async () => {
        asked.times += 1;
        if (asked.times <= failures) throw new Error("net::ERR_NETWORK_CHANGED");
        return new Response("not OpenCode");
      };
      return { asked, fetch };
    };

    it("downloads again after a short pause, still checking what it brings", async () => {
      vi.useFakeTimers();
      const { asked, fetch } = flaky(2);

      const installing = installedOpenCode({
        ...neverFetched,
        folder: "/nonexistent/atlas-coding-agent-retried",
        fetch,
      });
      const settled = expect(installing).rejects.toThrow(/didn't match its checksum/);
      await vi.runAllTimersAsync();

      await settled;
      expect(asked.times).toBe(3);
    });

    it("gives up after three tries, saying what the network said", async () => {
      vi.useFakeTimers();
      const { asked, fetch } = flaky(5);

      const installing = installedOpenCode({
        ...neverFetched,
        folder: "/nonexistent/atlas-coding-agent-offline",
        fetch,
      });
      const settled = expect(installing).rejects.toThrow("net::ERR_NETWORK_CHANGED");
      await vi.runAllTimersAsync();

      await settled;
      expect(asked.times).toBe(3);
    });

    it("downloads again when the server answers with an error, and says what it answered when it always does", async () => {
      vi.useFakeTimers();
      const answers = [503, 200];
      const asked = { times: 0 };
      const fetch = async () => {
        asked.times += 1;
        const status = answers.shift() ?? 502;
        return new Response(status === 200 ? "not OpenCode" : "Service Unavailable", { status });
      };

      const installing = installedOpenCode({
        ...neverFetched,
        folder: "/nonexistent/atlas-coding-agent-server-error",
        fetch,
      });
      const settled = expect(installing).rejects.toThrow(/didn't match its checksum/);
      await vi.runAllTimersAsync();
      await settled;
      expect(asked.times).toBe(2);

      const failing = installedOpenCode({
        ...neverFetched,
        folder: "/nonexistent/atlas-coding-agent-server-down",
        fetch,
      });
      const failed = expect(failing).rejects.toThrow(/502/);
      await vi.runAllTimersAsync();
      await failed;
      expect(asked.times).toBe(5);
    });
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
