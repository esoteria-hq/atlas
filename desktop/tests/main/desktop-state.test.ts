// What this computer remembers about itself: whether onboarding finished, the permissions last
// seen allowed, and the keys the rep chose here.
import { spawn } from "node:child_process";
import {
  chmodSync,
  closeSync,
  mkdirSync,
  mkdtempSync,
  openSync,
  readdirSync,
  readFileSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { describe, expect, it } from "vitest";
import {
  pressesTaught,
  readAudioPreferences,
  readCapsuleInRecordings,
  readDesktopState,
  readFoldersAsked,
  readKeyChoices,
  readOpenAtLoginSet,
  readPressesTaught,
  readSounds,
  writeDesktopState,
  writeFoldersAsked,
  writeKeyChoices,
  writePressesTaught,
  writeSounds,
} from "../../src/main/desktop-state";
import { defaultKeys, type KeyChoices } from "../../src/shared/keys";

// A key the file doesn't hold is this computer's default: a PC's compose key differs from a Mac's.
const THIS_COMPUTERS_KEYS = defaultKeys(process.platform);

const fresh = () =>
  join(mkdtempSync(join(tmpdir(), "atlas-state-")), ".atlas", "desktop-state.json");

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Settings a user changed from their defaults, as the file keeps them. */
const KEPT = {
  onboarded: true,
  grants_seen: ["mic"],
  sounds: false,
  capsule_in_recordings: true,
  open_at_login_set: true,
  audio: { microphones: [{ kind: "device", name: "Desk mic" }, { kind: "system" }], meetings: [] },
};
const KEPT_READ = [{ onboarded: true, grantsSeen: ["mic"] }, false, true, true, KEPT.audio];
const readsOfKept = (path: string): Promise<unknown[]> =>
  Promise.all([
    readDesktopState(path),
    readSounds(path),
    readCapsuleInRecordings(path),
    readOpenAtLoginSet(path),
    readAudioPreferences(path),
  ]);

describe("the desktop's own state", () => {
  it("a computer with nothing remembered hasn't onboarded", async () => {
    expect(await readDesktopState(fresh())).toEqual({ onboarded: false, grantsSeen: [] });
  });

  it("keeps onboarding finished and the permissions seen, across a relaunch", async () => {
    const path = fresh();
    writeDesktopState({ onboarded: true, grantsSeen: ["mic", "accessibility"] }, path);
    expect(await readDesktopState(path)).toEqual({
      onboarded: true,
      grantsSeen: ["mic", "accessibility"],
    });
  });

  it("keeps the folders the user was asked for, beside what else it remembers", async () => {
    const path = fresh();
    writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
    expect(readFoldersAsked(path)).toEqual([]);

    writeFoldersAsked(["downloads", "desktop"], path);

    expect(readFoldersAsked(path)).toEqual(["desktop", "downloads"]);
    expect(await readDesktopState(path)).toEqual({ onboarded: true, grantsSeen: ["mic"] });
  });

  // Live 2026-11-06: a relaunch read the file while the closing app rewrote it in place, found it
  // empty and opened on onboarding again. A save swaps a whole new file in: whatever opened the
  // file before reads the whole old one, never a cut one.
  // Windows can't replace a file this handle holds; a save there waits for it (the next test).
  it.skipIf(process.platform === "win32")(
    "a save never rewrites the file in place, so a read meanwhile sees it whole",
    async () => {
      const path = fresh();
      writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
      const before = openSync(path, "r");
      try {
        writeKeyChoices(THIS_COMPUTERS_KEYS, path);
        writeDesktopState({ onboarded: true, grantsSeen: ["mic", "accessibility"] }, path);
        expect(JSON.parse(readFileSync(before, "utf8"))).toEqual({
          onboarded: true,
          grants_seen: ["mic"],
        });
      } finally {
        closeSync(before);
      }
      expect(await readDesktopState(path)).toEqual({
        onboarded: true,
        grantsSeen: ["mic", "accessibility"],
      });
      expect(readdirSync(dirname(path))).toEqual(["desktop-state.json"]);
    },
  );

  // Windows refuses to replace a file another program has open, where a Mac or Linux swaps it in
  // under the reader: a save there waits for a reader of a moment to let go.
  it("a save while another program reads the file for a moment swaps the whole new file in", async () => {
    const path = fresh();
    writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
    const reader = spawn(process.execPath, [
      "-e",
      `const fs = require("node:fs");
       const held = fs.openSync(${JSON.stringify(path)}, "r");
       console.log("held");
       setTimeout(() => fs.closeSync(held), 300);`,
    ]);
    const done = new Promise((resolve) => reader.on("close", resolve));
    await new Promise((resolve) => reader.stdout.once("data", resolve));

    writeDesktopState({ onboarded: true, grantsSeen: ["mic", "accessibility"] }, path);

    await done;
    expect(await readDesktopState(path)).toEqual({
      onboarded: true,
      grantsSeen: ["mic", "accessibility"],
    });
    expect(readdirSync(dirname(path))).toEqual(["desktop-state.json"]);
  });

  // Live on the Windows dev VM 2026-12-05: a save while another program held the file with no
  // sharing read nothing, waited for the program to let go and swapped in a file of the one change,
  // losing onboarding, the window's place and the permissions seen.
  describe.runIf(process.platform === "win32")(
    "while another program holds it with no sharing",
    () => {
      const set = { onboarded: true, grants_seen: ["mic"], window: { x: 1, y: 2 }, sounds: false };

      /** Another program opens the file for reading and lets no one else open it, for `ms`: a
       * Bun that asks Windows itself (CreateFileW, no sharing), which lets go on time where a
       * busy runner's PowerShell let go of a 100 ms hold only after the save's half second. */
      async function hold(path: string, ms: number): Promise<{ done: Promise<unknown> }> {
        const holder = spawn(process.execPath, [
          "-e",
          `import { dlopen, FFIType, ptr } from "bun:ffi";
           const { symbols } = dlopen("kernel32.dll", {
             CreateFileW: {
               args: ["ptr", "u32", "u32", "ptr", "u32", "u32", "ptr"],
               returns: FFIType.ptr,
             },
             CloseHandle: { args: [FFIType.ptr], returns: FFIType.i32 },
           });
           const name = Buffer.from(${JSON.stringify(`${path}\0`)}, "utf16le");
           const handle = symbols.CreateFileW(ptr(name), 0x80000000, 0, null, 3, 0x80, null);
           if (typeof handle !== "number") process.exit(1);
           console.log("held");
           setTimeout(() => symbols.CloseHandle(handle), ${ms});`,
        ]);
        const done = new Promise((resolve) => holder.on("close", resolve));
        await new Promise((resolve, reject) => {
          holder.stdout.once("data", resolve);
          void done.then(() => reject(new Error("the holder ended before it held the file")));
        });
        return { done };
      }

      it("a save for a moment keeps every field and adds the change once the program lets go", async () => {
        const path = fresh();
        mkdirSync(dirname(path), { recursive: true });
        writeFileSync(path, JSON.stringify(set));
        const { done } = await hold(path, 100);

        writeSounds(true, path);

        await done;
        expect(JSON.parse(readFileSync(path, "utf8"))).toEqual({ ...set, sounds: true });
        expect(readdirSync(dirname(path))).toEqual(["desktop-state.json"]);
      });

      it("a save held past its wait fails, leaving the file whole and no copy beside it", async () => {
        const path = fresh();
        mkdirSync(dirname(path), { recursive: true });
        writeFileSync(path, JSON.stringify(set));
        const { done } = await hold(path, 3_000);

        expect(() => writeSounds(true, path)).toThrow();

        await done;
        expect(JSON.parse(readFileSync(path, "utf8"))).toEqual(set);
        expect(readdirSync(dirname(path))).toEqual(["desktop-state.json"]);
      });

      it("a setting read waits for the program to let go, and answers what the file keeps", async () => {
        const path = fresh();
        mkdirSync(dirname(path), { recursive: true });
        writeFileSync(path, JSON.stringify(KEPT));
        const { done } = await hold(path, 1_000);

        const reads = readsOfKept(path);
        expect(await Promise.race([reads, pause(500).then(() => "waiting")])).toBe("waiting");

        await done;
        expect(await reads).toEqual(KEPT_READ);
      });

      it("a read of the keys gives none while held since launch, then what this launch read", async () => {
        const saved = fresh();
        writeKeyChoices({ ...THIS_COMPUTERS_KEYS, composeMode: "tap" }, saved);
        const path = fresh();
        mkdirSync(dirname(path), { recursive: true });
        writeFileSync(path, readFileSync(saved));
        const first = await hold(path, 1_000);

        expect(readKeyChoices(path)).toBeNull();

        await first.done;
        expect(readKeyChoices(path)).toEqual({ ...THIS_COMPUTERS_KEYS, composeMode: "tap" });
        const again = await hold(path, 1_000);
        expect(readKeyChoices(path)).toEqual({ ...THIS_COMPUTERS_KEYS, composeMode: "tap" });
        await again.done;
      });
    },
  );

  // Live on the Windows dev VM (PR #109, left for later): a relaunch while another program held
  // the file opened on onboarding, and Sounds, the capsule in recordings and the microphone order
  // read as their defaults, until the next launch or visit.
  it.skipIf(process.platform === "win32" || process.getuid?.() === 0)(
    "a setting read from a file it can't read waits for it, and answers what it keeps",
    async () => {
      const path = fresh();
      mkdirSync(dirname(path), { recursive: true });
      writeFileSync(path, JSON.stringify(KEPT));
      chmodSync(path, 0o000);
      let reads: Promise<unknown[]>;
      try {
        reads = readsOfKept(path);
        expect(await Promise.race([reads, pause(600).then(() => "waiting")])).toBe("waiting");
      } finally {
        chmodSync(path, 0o600);
      }
      expect(await reads).toEqual(KEPT_READ);
    },
  );

  it.skipIf(process.platform === "win32" || process.getuid?.() === 0)(
    "a setting read from a file it can't read, once read or saved this launch, answers that",
    async () => {
      const path = fresh();
      mkdirSync(dirname(path), { recursive: true });
      writeFileSync(path, JSON.stringify({ ...KEPT, sounds: true }));
      await readsOfKept(path);
      writeSounds(false, path);
      chmodSync(path, 0o000);
      try {
        expect(await Promise.race([readsOfKept(path), pause(600).then(() => "waiting")])).toEqual(
          KEPT_READ,
        );
      } finally {
        chmodSync(path, 0o600);
      }
    },
  );

  it.skipIf(process.platform === "win32" || process.getuid?.() === 0)(
    "a read of the keys from a file this launch could never read gives none, not the defaults",
    () => {
      const path = fresh();
      mkdirSync(dirname(path), { recursive: true });
      writeFileSync(path, JSON.stringify({ keys: { compose_mode: "tap" } }));
      chmodSync(path, 0o000);
      try {
        expect(readKeyChoices(path)).toBeNull();
      } finally {
        chmodSync(path, 0o600);
      }
    },
  );

  it.skipIf(process.platform === "win32" || process.getuid?.() === 0)(
    "a save never writes over a file it can't read",
    () => {
      const path = fresh();
      writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
      chmodSync(path, 0o000);
      try {
        expect(() => writeSounds(false, path)).toThrow();
      } finally {
        chmodSync(path, 0o600);
      }
      expect(JSON.parse(readFileSync(path, "utf8"))).toEqual({
        onboarded: true,
        grants_seen: ["mic"],
      });
      expect(readdirSync(dirname(path))).toEqual(["desktop-state.json"]);
    },
  );

  it("an unreadable file, or a permission it doesn't know, counts for nothing", async () => {
    const path = fresh();
    writeDesktopState({ onboarded: true, grantsSeen: [] }, path);
    writeFileSync(path, JSON.stringify({ onboarded: "yes", grants_seen: ["mic", "camera"] }));
    expect(await readDesktopState(path)).toEqual({ onboarded: false, grantsSeen: ["mic"] });
    writeFileSync(path, "{ not json");
    expect(await readDesktopState(path)).toEqual({ onboarded: false, grantsSeen: [] });
  });

  it("a file that is not an object of fields counts for nothing, and the next write replaces it", async () => {
    const path = fresh();
    writeDesktopState({ onboarded: false, grantsSeen: [] }, path);
    for (const contents of ["[true]", "null", "7"]) {
      writeFileSync(path, contents);
      expect(await readDesktopState(path)).toEqual({ onboarded: false, grantsSeen: [] });
      expect(readKeyChoices(path)).toEqual(THIS_COMPUTERS_KEYS);
    }
    writeFileSync(path, JSON.stringify(["mic"]));
    writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
    expect(JSON.parse(readFileSync(path, "utf8"))).toEqual({
      onboarded: true,
      grants_seen: ["mic"],
    });
  });

  it("keeps the keys the user chose, which onboarding's own writes leave alone", async () => {
    const path = fresh();
    expect(readKeyChoices(path)).toEqual(THIS_COMPUTERS_KEYS);
    const chosen: KeyChoices = {
      dictate: { code: "KeyD", keycode: 2, modifiers: ["option", "shift"] },
      compose: { code: "KeyK", keycode: 40, modifiers: ["option", "command"] },
      dictateMode: "tap",
      composeMode: "hold",
    };
    writeKeyChoices(chosen, path);
    writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
    expect(readKeyChoices(path)).toEqual(chosen);
    expect(await readDesktopState(path)).toEqual({ onboarded: true, grantsSeen: ["mic"] });
  });

  it("a key it can't read is the default key", () => {
    const path = fresh();
    writeKeyChoices(THIS_COMPUTERS_KEYS, path);
    writeFileSync(
      path,
      JSON.stringify({
        keys: {
          dictate: { code: "KeyD", keycode: 99, modifiers: ["option"] },
          compose: { code: "Space", keycode: 49, modifiers: ["hyper"] },
          dictate_mode: "sometimes",
          compose_mode: "tap",
        },
      }),
    );
    expect(readKeyChoices(path)).toEqual({ ...THIS_COMPUTERS_KEYS, composeMode: "tap" });
  });
});

// A press asks how many presses were taught as its key goes down: the file is read once, not on
// every press for the life of the app, and written only while a press still counts.
describe("the presses taught", () => {
  it("are read from the file once and kept in step with it as presses count", () => {
    const path = fresh();
    writePressesTaught(1, path);
    const presses = pressesTaught(path);
    expect(presses.taught()).toBe(1);

    // Another write to the file isn't read again: the count already read stands.
    writePressesTaught(5, path);
    expect(presses.taught()).toBe(1);

    presses.count();
    expect(presses.taught()).toBe(2);
    expect(readPressesTaught(path)).toBe(2);
  });

  it.skipIf(process.platform === "win32" || process.getuid?.() === 0)(
    "a press counts on the count the file holds, never on one it couldn't read",
    () => {
      const path = fresh();
      mkdirSync(dirname(path), { recursive: true });
      writeFileSync(path, JSON.stringify({ presses_taught: 2 }));
      chmodSync(path, 0o000);
      const presses = pressesTaught(path);
      try {
        expect(presses.taught()).toBe(0);
        expect(() => presses.count()).not.toThrow();
      } finally {
        chmodSync(path, 0o600);
      }
      expect(readPressesTaught(path)).toBe(2);

      presses.count();
      expect(presses.taught()).toBe(3);
      expect(readPressesTaught(path)).toBe(3);
    },
  );
});
