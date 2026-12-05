// What this computer remembers about itself: whether onboarding finished, the permissions last
// seen allowed, and the keys the rep chose here.
import { spawn } from "node:child_process";
import {
  closeSync,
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
  readDesktopState,
  readFoldersAsked,
  readKeyChoices,
  readPressesTaught,
  writeDesktopState,
  writeFoldersAsked,
  writeKeyChoices,
  writePressesTaught,
} from "../../src/main/desktop-state";
import { defaultKeys, type KeyChoices } from "../../src/shared/keys";

// A key the file doesn't hold is this computer's default: a PC's compose key differs from a Mac's.
const THIS_COMPUTERS_KEYS = defaultKeys(process.platform);

const fresh = () =>
  join(mkdtempSync(join(tmpdir(), "atlas-state-")), ".atlas", "desktop-state.json");

describe("the desktop's own state", () => {
  it("a computer with nothing remembered hasn't onboarded", () => {
    expect(readDesktopState(fresh())).toEqual({ onboarded: false, grantsSeen: [] });
  });

  it("keeps onboarding finished and the permissions seen, across a relaunch", () => {
    const path = fresh();
    writeDesktopState({ onboarded: true, grantsSeen: ["mic", "accessibility"] }, path);
    expect(readDesktopState(path)).toEqual({
      onboarded: true,
      grantsSeen: ["mic", "accessibility"],
    });
  });

  it("keeps the folders the user was asked for, beside what else it remembers", () => {
    const path = fresh();
    writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
    expect(readFoldersAsked(path)).toEqual([]);

    writeFoldersAsked(["downloads", "desktop"], path);

    expect(readFoldersAsked(path)).toEqual(["desktop", "downloads"]);
    expect(readDesktopState(path)).toEqual({ onboarded: true, grantsSeen: ["mic"] });
  });

  // Live 2026-11-06: a relaunch read the file while the closing app rewrote it in place, found it
  // empty and opened on onboarding again. A save swaps a whole new file in: whatever opened the
  // file before reads the whole old one, never a cut one.
  // Windows can't replace a file this handle holds; a save there waits for it (the next test).
  it.skipIf(process.platform === "win32")(
    "a save never rewrites the file in place, so a read meanwhile sees it whole",
    () => {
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
      expect(readDesktopState(path)).toEqual({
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
    expect(readDesktopState(path)).toEqual({
      onboarded: true,
      grantsSeen: ["mic", "accessibility"],
    });
    expect(readdirSync(dirname(path))).toEqual(["desktop-state.json"]);
  });

  it("an unreadable file, or a permission it doesn't know, counts for nothing", () => {
    const path = fresh();
    writeDesktopState({ onboarded: true, grantsSeen: [] }, path);
    writeFileSync(path, JSON.stringify({ onboarded: "yes", grants_seen: ["mic", "camera"] }));
    expect(readDesktopState(path)).toEqual({ onboarded: false, grantsSeen: ["mic"] });
    writeFileSync(path, "{ not json");
    expect(readDesktopState(path)).toEqual({ onboarded: false, grantsSeen: [] });
  });

  it("a file that is not an object of fields counts for nothing, and the next write replaces it", () => {
    const path = fresh();
    writeDesktopState({ onboarded: false, grantsSeen: [] }, path);
    for (const contents of ["[true]", "null", "7"]) {
      writeFileSync(path, contents);
      expect(readDesktopState(path)).toEqual({ onboarded: false, grantsSeen: [] });
      expect(readKeyChoices(path)).toEqual(THIS_COMPUTERS_KEYS);
    }
    writeFileSync(path, JSON.stringify(["mic"]));
    writeDesktopState({ onboarded: true, grantsSeen: ["mic"] }, path);
    expect(JSON.parse(readFileSync(path, "utf8"))).toEqual({
      onboarded: true,
      grants_seen: ["mic"],
    });
  });

  it("keeps the keys the rep chose, which onboarding's own writes leave alone", () => {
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
    expect(readDesktopState(path)).toEqual({ onboarded: true, grantsSeen: ["mic"] });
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
});
