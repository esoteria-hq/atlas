// A native helper's command is done on a platform only when the conformance suite runs it there
// (native/contract.md, Conformance): every command a table of the contract marks done or written
// for the Mac or Windows is asked on that platform by native/conformance/run.py, as
// native/conformance/asks.py reads its cases.
import { execFileSync, spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const NATIVE = join(import.meta.dirname, "../native");
/** Python by the name this computer has it under (a PC's is `python`), or null when the PATH has
 * none, as on a PC nobody installed it on. */
const PYTHON =
  ["python3", "python"].find((name) => spawnSync(name, ["--version"]).status === 0) ?? null;
const PLATFORMS = ["macos", "windows"] as const;
type Platform = (typeof PLATFORMS)[number];

// A command table's header, and a row of it: the command, then the Mac's and Windows's status.
const HEAD = /^\| `cmd` +\| Mac +\| Windows +\|/;
const STATUS = String.raw`(\*\*done\*\*|written|—)`;
const ROW = new RegExp(String.raw`^\| \`([a-z][a-z0-9-]*)\` +\| ${STATUS} +\| ${STATUS} +\|`);
const RULE = /^\|[\s|:-]+$/;

interface Read {
  /** Each command marked done or written, with the platform its column is. */
  finished: { command: string; platform: Platform }[];
  /** The rows of a command table this can't read: a status other than **done**, written or —. */
  unread: string[];
}

/** What the contract's command tables say is done or written on each platform. */
function readContract(contract: string): Read {
  const read: Read = { finished: [], unread: [] };
  let inTable = false;
  for (const line of contract.split("\n")) {
    if (HEAD.test(line)) inTable = true;
    else if (!line.startsWith("|")) inTable = false;
    else if (inTable && !RULE.test(line)) {
      const row = ROW.exec(line);
      const [, command, ...cells] = row ?? [];
      if (!row || !command) read.unread.push(line.slice(0, 60).trimEnd());
      else
        PLATFORMS.forEach((platform, index) => {
          if (cells[index] !== "—") read.finished.push({ command, platform });
        });
    }
  }
  return read;
}

/** The commands the suite asks on each platform, as CI runs it (CI set, so `paste` runs). */
function askedCommands(): Record<Platform, Set<string>> {
  const said: unknown = JSON.parse(
    execFileSync(PYTHON ?? "python3", [join(NATIVE, "conformance", "asks.py")], {
      encoding: "utf8",
      env: { ...process.env, CI: "1" },
    }),
  );
  const listed = (platform: Platform): Set<string> => {
    const names: unknown =
      typeof said === "object" && said !== null ? Reflect.get(said, platform) : undefined;
    if (!Array.isArray(names)) throw new Error(`asks.py named no list for ${platform}`);
    return new Set(names.filter((name): name is string => typeof name === "string"));
  };
  return { macos: listed("macos"), windows: listed("windows") };
}

describe("the native helper's contract", () => {
  it("reads every row of the contract's command tables", () => {
    const { finished, unread } = readContract(readFileSync(join(NATIVE, "contract.md"), "utf8"));
    expect(
      unread,
      "rows of native/contract.md's command tables this test can't read: write the command in " +
        "backticks (a-z, 0-9, -) and each platform's status as **done**, written or —",
    ).toEqual([]);
    expect(finished.length).toBeGreaterThan(40);
  });

  // The suite's cases are read by its own Python (asks.py): skipped where the PATH has none.
  it.skipIf(PYTHON === null)(
    "marks a command done on a platform only when the conformance suite asks for it there",
    () => {
      const { finished } = readContract(readFileSync(join(NATIVE, "contract.md"), "utf8"));
      const asked = askedCommands();
      expect(
        finished.filter(({ command, platform }) => !asked[platform].has(command)),
        "marked done or written in native/contract.md for a platform but never asked there in " +
          "native/conformance/: add its case to conformance/run.py for that platform, or mark it not done",
      ).toEqual([]);
    },
  );

  it("reads each platform's column, a name with digits, and refuses a row it can't read", () => {
    expect(
      readContract(
        [
          "| `cmd`   | Mac      | Windows  | Request |",
          "| ------- | -------- | -------- | ------- |",
          "| `ping`  | **done** | **done** | — |",
          "| `beep`  | —        | written  | — |",
          "| `ocr2`  | **done** | —        | — |",
          "| `later` | —        | —        | — |",
          "| `typo`  | Done     | —        | — |",
          "",
          "| `cmd`   | Means |",
          "| `other` | not a command table |",
        ].join("\n"),
      ),
    ).toEqual({
      finished: [
        { command: "ping", platform: "macos" },
        { command: "ping", platform: "windows" },
        { command: "beep", platform: "windows" },
        { command: "ocr2", platform: "macos" },
      ],
      unread: ["| `typo`  | Done     | —        | — |"],
    });
  });
});
