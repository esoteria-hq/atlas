// Show the capsule in recordings (main/capsule-recordings.ts): off on a computer that
// never chose, kept across a relaunch with this computer's own settings, and told to the capsule
// window at start and on each change.
import { chmodSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it } from "vitest";
import { capsuleRecordings } from "../../src/main/capsule-recordings";
import { readDesktopState, writeDesktopState } from "../../src/main/desktop-state";
import { hold } from "./held-file";

const fresh = () =>
  join(mkdtempSync(join(tmpdir(), "atlas-recordings-")), ".atlas", "desktop-state.json");

function capsuleTold() {
  const told: boolean[] = [];
  return { told, capsule: { setInRecordings: (on: boolean) => told.push(on) } };
}

describe("show the capsule in recordings", () => {
  it("is off where the user never chose, and the capsule is told so at start", async () => {
    const { told, capsule } = capsuleTold();
    const recordings = capsuleRecordings({ capsule, path: fresh() });
    expect(await recordings.read()).toBe(false);
    expect(told).toEqual([false]);
  });

  it("keeps the user's choice across a relaunch, beside what else this computer remembers", async () => {
    const path = fresh();
    writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
    const { told, capsule } = capsuleTold();
    const recordings = capsuleRecordings({ capsule, path });
    expect(await recordings.read()).toBe(false);
    expect(recordings.set(true)).toBe(true);
    expect(told).toEqual([false, true]);

    const relaunched = capsuleTold();
    expect(await capsuleRecordings({ capsule: relaunched.capsule, path }).read()).toBe(true);
    expect(relaunched.told).toEqual([true]);
    expect(await readDesktopState(path)).toEqual({ onboarded: true, grantsSeen: ["mic"] });

    expect(recordings.set(false)).toBe(false);
    expect(await capsuleRecordings({ capsule: capsuleTold().capsule, path }).read()).toBe(false);
  });

  it("a choice it can't save leaves the capsule as it was and answers what is kept", async () => {
    const { told, capsule } = capsuleTold();
    const aFile = join(mkdtempSync(join(tmpdir(), "atlas-recordings-")), "a-file");
    writeFileSync(aFile, "");
    const recordings = capsuleRecordings({
      capsule,
      path: join(aFile, "no-such-folder", "state.json"),
    });
    expect(await recordings.read()).toBe(false);
    expect(recordings.set(true)).toBe(false);
    expect(told).toEqual([false]);
  });

  // Live on the Windows dev VM 2026-12-05: while another program held the file, the save failed
  // and a read failed too, so the switch answered the default as though it were kept.
  it.skipIf(process.platform === "win32" || process.getuid?.() === 0)(
    "a choice it can't save while the file can't be read answers the switch as it was",
    () => {
      const path = fresh();
      const { capsule } = capsuleTold();
      const recordings = capsuleRecordings({ capsule, path });
      expect(recordings.set(true)).toBe(true);
      chmodSync(path, 0o000);
      try {
        expect(recordings.set(false)).toBe(true);
      } finally {
        chmodSync(path, 0o600);
      }
    },
  );

  // Live on the Windows dev VM (PR #109, left for later): relaunched while another program held the
  // file, the capsule was told the default, and recordings hid it though the user chose to show it.
  // The release's Windows x64 build reads the file through another program's hold, which
  // windows-desktop's PCs never do (0.1.11's release runs 47651621506 and 47661598798, with the
  // holder holding it in dry run 47664776786): this runs on every merge there, not in a release
  // (RELEASE_TAG), until that build's difference is found.
  it.runIf(process.platform === "win32" && !process.env.RELEASE_TAG)(
    "the capsule is told the user's choice once another program lets go of the file at start",
    async () => {
      const path = fresh();
      mkdirSync(dirname(path), { recursive: true });
      writeFileSync(path, JSON.stringify({ onboarded: true, capsule_in_recordings: true }));
      const { done } = await hold(path, 1_000);
      const { told, capsule } = capsuleTold();
      const recordings = capsuleRecordings({ capsule, path });
      await new Promise((resolve) => setTimeout(resolve, 500));
      expect(told).toEqual([]);

      await done;
      await new Promise((resolve) => setTimeout(resolve, 500));
      expect(told).toEqual([true]);
      expect(await recordings.read()).toBe(true);
    },
  );
});
