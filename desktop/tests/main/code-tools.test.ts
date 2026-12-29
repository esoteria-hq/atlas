// Unit and integration tests for Atlas Code's sandboxed workspace tool runner (`code.*`).
import { execFileSync } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  symlinkSync,
  utimesSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  applyExactEdit,
  applyHashlineEdits,
  classifyShellCommand,
  type CodeToolHandlers,
  type CodeToolsOptions,
  type CodeToolsPorts,
  DEFAULT_MAX_INLINE_CHARS,
  formatHashlines,
  isWithinDirectory,
  lineHash,
  localCodeTools,
  type LocalCodeTools,
  OUTPUTS_DIR,
  type ResolvedWorkspacePath,
  resolveWorkspacePath,
  resolveWorkspaceRoot,
  type ShellClassification,
  type SpilledOutput,
  spillOutput,
  splitFileLines,
  unifiedDiff,
} from "../../src/main/code-tools";
import { createSearchOps } from "../../src/main/code-tools/search-ops";
import { createFileOps } from "../../src/main/code-tools/file-ops";
import { jobBoxProfile } from "../../src/main/coding-jobs/box";
import type { BoxedJob, JobBox } from "../../src/main/coding-jobs/job-box";
import { linuxBoxArgs } from "../../src/main/coding-jobs/linux-box";
import { answerer, CONNECTOR_OF, DeviceRefused, isDeviceMethod } from "../../src/main/device/asks";
import { localApps } from "../../src/main/device/local-apps";
import { stopTree } from "../../src/main/mac-commands/shell";
import { offLimitsOn } from "../../src/main/mac-files/off-limits";

const WINDOWS = process.platform === "win32";

function makePassThroughBox(seen: BoxedJob[]): JobBox {
  return {
    around: (job) => {
      seen.push(job);
      return { program: "/usr/bin/env", args: ["--"] };
    },
    holdsAll: false,
  };
}

describe("Atlas Code workspace tools", () => {
  let sandboxRoot = "";
  let workspace = "";
  let outsideDir = "";
  const runners: LocalCodeTools[] = [];

  beforeEach(() => {
    sandboxRoot = realpathSync(mkdtempSync(join(tmpdir(), "atlas-code-tools-")));
    workspace = join(sandboxRoot, "workspace");
    outsideDir = join(sandboxRoot, "outside");
    mkdirSync(workspace, { recursive: true });
    mkdirSync(outsideDir, { recursive: true });
  });

  afterEach(async () => {
    for (const runner of runners.splice(0)) {
      runner.stopAll();
    }
    rmSync(sandboxRoot, { recursive: true, force: true });
  });

  function makeRunner(overrides?: {
    box?: JobBox;
    offLimits?: (real: string) => boolean;
    options?: CodeToolsOptions;
  }): LocalCodeTools {
    const ports: CodeToolsPorts = {
      home: sandboxRoot,
      env: { PATH: process.env["PATH"] ?? "/usr/bin:/bin", HOME: sandboxRoot },
      shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
      boxShell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
      stop: stopTree(process.platform),
      ...(overrides?.box !== undefined && { box: overrides.box }),
      ...(overrides?.offLimits !== undefined && { offLimits: overrides.offLimits }),
      ...(overrides?.options !== undefined && { options: overrides.options }),
    };
    const made = localCodeTools(ports);
    runners.push(made);
    return made;
  }

  describe("hashline formatting, edits, and diffs", () => {
    it("computes deterministic FNV-1a 2-char hex hashes matching Python", () => {
      expect(lineHash("")).toBe("c5");
      expect(lineHash("hello")).toBe("57");
      expect(lineHash("hello\r")).toBe("57");
      expect(lineHash("const x = 42;")).toBe("ab");
      expect(lineHash("café 🚀")).toBe("0d");

      const formatted = formatHashlines(["alpha", "beta\r"], 10);
      expect(formatted).toBe(`10:${lineHash("alpha")}|alpha\n11:${lineHash("beta")}|beta`);
      expect(splitFileLines("a\r\nb\r\n")).toEqual({
        lines: ["a", "b"],
        eol: "\r\n",
        hasTrailingNewline: true,
      });
    });

    it("applies replace, insert_after, and delete edits bottom-up", () => {
      const original = "one\ntwo\nthree\nfour\nfive\n";
      const h1 = lineHash("one");
      const h2 = lineHash("two");
      const h3 = lineHash("three");
      const h5 = lineHash("five");

      const updated = applyHashlineEdits(original, [
        {
          op: "replace",
          start_ref: `2:${h2}`,
          end_ref: `3:${h3}`,
          content: "TWO\nTHREE_A\nTHREE_B",
        },
        { op: "insert_after", start_ref: `5:${h5}`, content: "six" },
        { op: "delete", start_ref: `1:${h1}` },
      ]);

      expect(updated).toBe("TWO\nTHREE_A\nTHREE_B\nfour\nfive\nsix\n");
    });

    it("rejects stale hashes with actual surrounding lines and rejects overlapping edits", () => {
      const original = "alpha\nbeta\ngamma\ndelta\n";
      const badHash = lineHash("beta") === "00" ? "ff" : "00";

      expect(() =>
        applyHashlineEdits(original, [
          { op: "replace", start_ref: `2:${badHash}`, content: "BETA" },
        ]),
      ).toThrow(/Hash mismatch at line 2.*beta/s);

      expect(() =>
        applyHashlineEdits(original, [
          {
            op: "replace",
            start_ref: `1:${lineHash("alpha")}`,
            end_ref: `3:${lineHash("gamma")}`,
            content: "X",
          },
          { op: "delete", start_ref: `2:${lineHash("beta")}` },
        ]),
      ).toThrow(/Overlapping edit ranges/);
    });

    it("applies exact-match edits and guards uniqueness and special replacement tokens", () => {
      expect(applyExactEdit("a = 1\nb = 2\n", "a = 1", "a = $& + 10")).toBe("a = $& + 10\nb = 2\n");
      expect(applyExactEdit("foo foo foo", "foo", "bar", true)).toBe("bar bar bar");
      expect(() => applyExactEdit("foo foo", "foo", "bar", false)).toThrow(/matched 2 times/);
      expect(() => applyExactEdit("foo", "missing", "bar")).toThrow(/not found/);
      expect(() => applyExactEdit("foo", "", "bar")).toThrow(/must not be empty/);
    });

    it("produces unified diffs with exact added and removed counts", () => {
      const { diff, added, removed } = unifiedDiff("src/app.ts", "a\nb\nc\n", "a\nB1\nB2\nc\n");
      expect(added).toBe(2);
      expect(removed).toBe(1);
      expect(diff).toContain("--- a/src/app.ts");
      expect(diff).toContain("+++ b/src/app.ts");
      expect(diff).toContain("-b");
      expect(diff).toContain("+B1");
      expect(diff).toContain("+B2");
      expect(unifiedDiff("src/app.ts", "same\n", "same\n")).toEqual({
        diff: "",
        added: 0,
        removed: 0,
      });
    });
  });

  describe("workspace boundary and output spilling", () => {
    it("resolves files inside workspace and refuses traversal, symlinks, and off-limits paths", () => {
      const root = resolveWorkspaceRoot(workspace);
      writeFileSync(join(workspace, "ok.txt"), "hello\n");
      writeFileSync(join(outsideDir, "secret.txt"), "top secret\n");

      const ok: ResolvedWorkspacePath = resolveWorkspacePath(root, "ok.txt", { mustExist: true });
      expect(ok.relative).toBe("ok.txt");
      expect(isWithinDirectory(root, ok.real)).toBe(true);

      expect(() => resolveWorkspacePath(root, "../outside/secret.txt")).toThrow(DeviceRefused);
      try {
        resolveWorkspacePath(root, "../outside/secret.txt");
      } catch (error) {
        expect(error).toBeInstanceOf(DeviceRefused);
        expect((error as DeviceRefused).code).toBe("off_limits");
      }

      if (!WINDOWS) {
        symlinkSync(join(outsideDir, "secret.txt"), join(workspace, "link-secret.txt"));
        symlinkSync(join(outsideDir, "future.txt"), join(workspace, "dangling-escape.txt"));
        symlinkSync(outsideDir, join(workspace, "link-dir"));

        expect(() => resolveWorkspacePath(root, "link-secret.txt")).toThrow(/escapes workspace/);
        expect(() => resolveWorkspacePath(root, "dangling-escape.txt")).toThrow(
          /escapes workspace/,
        );
        expect(() => resolveWorkspacePath(root, "link-dir/new-file.txt")).toThrow(
          /escapes workspace/,
        );
      }

      const offLimits = offLimitsOn(sandboxRoot, [], sandboxRoot);
      writeFileSync(join(workspace, ".env"), "SECRET=1\n");
      expect(() => resolveWorkspacePath(root, ".env", { offLimits })).toThrow(/off-limits/);
    });

    it.skipIf(WINDOWS)(
      "refuses cyclic symlinks and dangling directory symlinks escaping workspace",
      () => {
        const root = resolveWorkspaceRoot(workspace);

        symlinkSync(join(workspace, "self-loop"), join(workspace, "self-loop"));

        symlinkSync(join(workspace, "cycle-b"), join(workspace, "cycle-a"));
        symlinkSync(join(workspace, "cycle-a"), join(workspace, "cycle-b"));

        symlinkSync(join(outsideDir, "outside-loop"), join(workspace, "cross-loop"));
        symlinkSync(join(workspace, "cross-loop"), join(outsideDir, "outside-loop"));

        symlinkSync(join(outsideDir, "future-dir"), join(workspace, "dangling-dir"));

        for (const name of ["self-loop", "cycle-a", "cross-loop", "self-loop/sub/file.txt"]) {
          for (const mustExist of [true, false]) {
            let caught: unknown;
            try {
              resolveWorkspacePath(root, name, { mustExist });
            } catch (error) {
              caught = error;
            }
            expect(caught).toBeInstanceOf(DeviceRefused);
            expect((caught as DeviceRefused).code).toBe("bad_request");
          }
        }

        let escapeCaught: unknown;
        try {
          resolveWorkspacePath(root, "dangling-dir/sub/file.txt", { mustExist: false });
        } catch (error) {
          escapeCaught = error;
        }
        expect(escapeCaught).toBeInstanceOf(DeviceRefused);
        expect((escapeCaught as DeviceRefused).code).toBe("off_limits");

        let missingCaught: unknown;
        try {
          resolveWorkspacePath(root, "dangling-dir/sub/file.txt", { mustExist: true });
        } catch (error) {
          missingCaught = error;
        }
        expect(missingCaught).toBeInstanceOf(DeviceRefused);
        expect((missingCaught as DeviceRefused).code).toBe("not_found");
      },
    );

    it("spills oversized output to .atlas-code/outputs and preserves small output inline", () => {
      expect(DEFAULT_MAX_INLINE_CHARS).toBeGreaterThan(1000);
      expect(OUTPUTS_DIR).toBe(".atlas-code/outputs");

      const small: SpilledOutput = spillOutput(workspace, "test", "short", 100);
      expect(small).toEqual({ text: "short", truncated: false, spilledPath: null });

      const bigText = "x".repeat(500);
      const spilled = spillOutput(workspace, "test", bigText, 120);
      expect(spilled.truncated).toBe(true);
      expect(spilled.spilledPath).toMatch(/^\.atlas-code\/outputs\/test-[0-9a-f]+\.txt$/);
      expect(spilled.text.length).toBeLessThanOrEqual(120);
      const saved = readFileSync(join(workspace, spilled.spilledPath ?? ""), "utf8");
      expect(saved).toBe(bigText);
    });
  });

  describe("shell safety classification", () => {
    it("classifies allowlisted read-only pipelines, mutating commands, and forbidden commands", () => {
      const check = (cmd: string): ShellClassification => classifyShellCommand(cmd);

      expect(check("git status | head -n 10")).toMatchObject({
        safety: "read_only",
        commands: ["git", "head"],
      });
      expect(check("FOO=1 rg 'hello' src/ | wc -l")).toMatchObject({
        safety: "read_only",
        commands: ["rg", "wc"],
      });
      expect(
        check("git diff && git log -n 5 && git show HEAD && git rev-parse HEAD"),
      ).toMatchObject({
        safety: "read_only",
      });
      expect(check("git branch -a")).toMatchObject({ safety: "read_only" });
      expect(check("find . -name '*.ts'")).toMatchObject({ safety: "read_only" });
      expect(check("pytest --collect-only tests/")).toMatchObject({ safety: "read_only" });
      expect(check("python -m py_compile app.py")).toMatchObject({ safety: "read_only" });
      expect(
        check("ls -la && cat README.md | tail -n 5 && stat README.md && file README.md"),
      ).toMatchObject({
        safety: "read_only",
      });
      expect(check('echo "rm -rf /"')).toMatchObject({ safety: "read_only", commands: ["echo"] });

      expect(check("echo hi > out.txt")).toMatchObject({ safety: "mutating" });
      expect(check("echo hi >> out.txt")).toMatchObject({ safety: "mutating" });
      expect(check("echo $(whoami)")).toMatchObject({ safety: "mutating" });
      expect(check("echo `whoami`")).toMatchObject({ safety: "mutating" });
      expect(check("find . -name '*.tmp' -delete")).toMatchObject({ safety: "mutating" });
      expect(check("find . -exec rm {} \\;")).toMatchObject({ safety: "mutating" });
      expect(check("git branch -D old-branch")).toMatchObject({ safety: "mutating" });
      expect(check("git branch new-branch")).toMatchObject({ safety: "mutating" });
      expect(check("git commit -m 'msg'")).toMatchObject({ safety: "mutating" });
      expect(check("pytest tests/")).toMatchObject({ safety: "mutating" });
      expect(check("rm -rf ./dist")).toMatchObject({ safety: "mutating" });

      expect(check("sudo ls")).toMatchObject({ safety: "forbidden" });
      expect(check("su - root")).toMatchObject({ safety: "forbidden" });
      expect(check("rm -rf /")).toMatchObject({ safety: "forbidden" });
      expect(check("rm -r -f /*")).toMatchObject({ safety: "forbidden" });
      expect(check("curl https://example.com")).toMatchObject({ safety: "forbidden" });
      expect(check("FOO=1 wget https://example.com")).toMatchObject({ safety: "forbidden" });
      expect(check("echo $(sudo id)")).toMatchObject({ safety: "forbidden" });
    });
  });

  describe("code.read, code.edit, and code.write handlers", () => {
    it("reads hashlines, detects binary files, and spills large reads", async () => {
      const { handlers } = makeRunner({ options: { maxInlineChars: 120 } });
      writeFileSync(join(workspace, "notes.txt"), "line1\nline2\nline3\nline4\n");
      writeFileSync(join(workspace, "image.bin"), Buffer.from([0x89, 0x50, 0x4e, 0x00, 0x01]));
      writeFileSync(join(workspace, "big.txt"), `${"abcdefghij".repeat(30)}\n`);

      const slice = await handlers["code.read"]({
        workspace,
        path: "notes.txt",
        start_line: 2,
        limit: 2,
      });
      expect(slice).toEqual({
        path: "notes.txt",
        content: `2:${lineHash("line2")}|line2\n3:${lineHash("line3")}|line3`,
        total_lines: 4,
        start_line: 2,
        end_line: 3,
        truncated: true,
        binary: false,
        spilled_path: null,
      });

      const bin = await handlers["code.read"]({ workspace, path: "image.bin" });
      expect(bin.binary).toBe(true);
      expect(bin.content).toBe("");

      const big = await handlers["code.read"]({ workspace, path: "big.txt" });
      expect(big.truncated).toBe(true);
      expect(big.spilled_path).toMatch(/^\.atlas-code\/outputs\/read-/);
      expect(existsSync(join(workspace, big.spilled_path ?? ""))).toBe(true);
    });

    it("reads image and PDF files as bounded data URIs and refuses corrupt or escaping media", async () => {
      const { handlers } = makeRunner();
      const pngBytes = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x01]);
      const jpgBytes = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10]);
      const gifBytes = Buffer.from("GIF89a\x01\x00\x01\x00", "latin1");
      const webpBytes = Buffer.from("RIFF\x10\x00\x00\x00WEBP", "latin1");
      const pdfBytes = Buffer.from("%PDF-1.4\n%test\n%%EOF\n", "utf8");

      writeFileSync(join(workspace, "shot.png"), pngBytes);
      writeFileSync(join(workspace, "photo.jpg"), jpgBytes);
      writeFileSync(join(workspace, "anim.gif"), gifBytes);
      writeFileSync(join(workspace, "mock.webp"), webpBytes);
      writeFileSync(join(workspace, "spec.pdf"), pdfBytes);
      writeFileSync(join(workspace, "spoof.png"), Buffer.from("not a png", "utf8"));
      writeFileSync(join(outsideDir, "secret.pdf"), pdfBytes);
      if (!WINDOWS) {
        symlinkSync(join(outsideDir, "secret.pdf"), join(workspace, "escape.pdf"));
      }

      const png = await handlers["code.read"]({ workspace, path: "shot.png" });
      expect(png.binary).toBe(true);
      expect(png.content).toBe(`data:image/png;base64,${pngBytes.toString("base64")}`);

      const jpg = await handlers["code.read"]({ workspace, path: "photo.jpg" });
      expect(jpg.content).toBe(`data:image/jpeg;base64,${jpgBytes.toString("base64")}`);

      const gif = await handlers["code.read"]({ workspace, path: "anim.gif" });
      expect(gif.content).toBe(`data:image/gif;base64,${gifBytes.toString("base64")}`);

      const webp = await handlers["code.read"]({ workspace, path: "mock.webp" });
      expect(webp.content).toBe(`data:image/webp;base64,${webpBytes.toString("base64")}`);

      const pdf = await handlers["code.read"]({ workspace, path: "spec.pdf" });
      expect(pdf.binary).toBe(true);
      expect(pdf.content).toBe(`data:application/pdf;base64,${pdfBytes.toString("base64")}`);

      await expect(handlers["code.read"]({ workspace, path: "spoof.png" })).rejects.toThrow(
        DeviceRefused,
      );
      if (!WINDOWS) {
        await expect(handlers["code.read"]({ workspace, path: "escape.pdf" })).rejects.toThrow(
          /escapes workspace/,
        );
      }

      const cappedOps = createFileOps({ env: {}, maxInlineChars: 1000, maxMediaBytes: 8 });
      await expect(cappedOps["code.read"]({ workspace, path: "shot.png" })).rejects.toThrow(
        /safe read limit/,
      );
      await expect(cappedOps["code.read"]({ workspace, path: "spec.pdf" })).rejects.toThrow(
        /safe read limit/,
      );
    });

    it("edits atomically via hashline and exact strategies, and writes new nested files", async () => {
      const { handlers } = makeRunner();
      const created = await handlers["code.write"]({
        workspace,
        path: "nested/dir/hello.ts",
        content: "const a = 1;\nconst b = 2;\n",
      });
      expect(created.created).toBe(true);
      expect(created.added).toBe(2);
      expect(created.removed).toBe(0);

      const editedHash = await handlers["code.edit"]({
        workspace,
        path: "nested/dir/hello.ts",
        edits: [
          {
            op: "replace",
            start_ref: `2:${lineHash("const b = 2;")}`,
            content: "const b = 20;",
          },
        ],
      });
      expect(editedHash.strategy).toBe("hashline");
      expect(editedHash.added).toBe(1);
      expect(editedHash.removed).toBe(1);
      expect(readFileSync(join(workspace, "nested/dir/hello.ts"), "utf8")).toBe(
        "const a = 1;\nconst b = 20;\n",
      );

      const editedExact = await handlers["code.edit"]({
        workspace,
        path: "nested/dir/hello.ts",
        old_string: "const a = 1;",
        new_string: "const a = 100;",
      });
      expect(editedExact.strategy).toBe("exact");
      expect(readFileSync(join(workspace, "nested/dir/hello.ts"), "utf8")).toBe(
        "const a = 100;\nconst b = 20;\n",
      );

      const overwritten = await handlers["code.write"]({
        workspace,
        path: "nested/dir/hello.ts",
        content: "export const done = true;\n",
      });
      expect(overwritten.created).toBe(false);
      expect(overwritten.removed).toBe(2);
      expect(overwritten.added).toBe(1);
    });
  });

  describe("code.grep and code.glob handlers", () => {
    it.each([
      ["ripgrep", undefined],
      ["Node", null],
    ])("lets the windows go on while it reads what %s found", async (_with, rgBinary) => {
      for (const name of ["a", "b", "c", "d"]) {
        writeFileSync(join(workspace, `${name}.ts`), "needle\n");
      }
      let waiting = false;
      let wentOn = 0;
      const slowly = (real: string): boolean => {
        if (!waiting && real.endsWith(".ts")) {
          waiting = true;
          setImmediate(() => {
            waiting = false;
            wentOn += 1;
          });
        }
        const until = performance.now() + 10;
        while (performance.now() < until);
        return false;
      };
      const search = createSearchOps({ maxInlineChars: 1000, offLimits: slowly, rgBinary });

      expect((await search["code.grep"]({ workspace, pattern: "needle" })).total_matches).toBe(4);
      expect(wentOn).toBeGreaterThanOrEqual(3);
      wentOn = 0;
      expect((await search["code.glob"]({ workspace })).total_files).toBe(4);
      expect(wentOn).toBeGreaterThanOrEqual(3);
    });

    it("searches with hashes, spills truncated results, and works in both rg and Node fallback modes", async () => {
      mkdirSync(join(workspace, "src"), { recursive: true });
      mkdirSync(join(workspace, "node_modules", "pkg"), { recursive: true });
      writeFileSync(join(workspace, "src", "one.ts"), "needle alpha\nneedle beta\nneedle gamma\n");
      writeFileSync(join(workspace, "src", "two.md"), "needle doc\n");
      writeFileSync(join(workspace, "node_modules", "pkg", "ignored.ts"), "needle ignored\n");

      // Adjust mtimes so two.md is strictly newer than one.ts for glob ordering checks.
      const older = new Date(Date.now() - 10_000);
      const newer = new Date(Date.now());
      utimesSync(join(workspace, "src", "one.ts"), older, older);
      utimesSync(join(workspace, "src", "two.md"), newer, newer);

      for (const rgBinary of [undefined, null] as const) {
        const { handlers } = makeRunner({
          options: rgBinary === null ? { rgBinary: null } : {},
        });

        const grep = await handlers["code.grep"]({
          workspace,
          pattern: "needle",
          glob: "*.ts",
          max_matches: 2,
        });
        expect(grep.total_matches).toBe(3);
        expect(grep.matches).toHaveLength(2);
        expect(grep.truncated).toBe(true);
        expect(grep.spilled_path).toMatch(/^\.atlas-code\/outputs\/grep-/);
        expect(grep.matches[0]).toEqual({
          path: "src/one.ts",
          line: 1,
          hash: lineHash("needle alpha"),
          text: "needle alpha",
        });

        const globAll = await handlers["code.glob"]({ workspace, limit: 10 });
        expect(globAll.files).toEqual(["src/two.md", "src/one.ts"]);
        expect(globAll.truncated).toBe(false);

        const globTs = await handlers["code.glob"]({
          workspace,
          pattern: "*.ts",
          path: "src",
          limit: 1,
        });
        expect(globTs.files).toEqual(["src/one.ts"]);
        expect(globTs.total_files).toBe(1);
        expect(globTs.truncated).toBe(false);
      }
    });
  });

  describe.skipIf(WINDOWS)("code.shell, code.shell_check, and code.shell_stop handlers", () => {
    it("runs commands through JobBox when sandboxed, allows unsandboxed override, and spills output", async () => {
      const seenBoxes: BoxedJob[] = [];
      const { handlers } = makeRunner({
        box: makePassThroughBox(seenBoxes),
        options: { maxInlineChars: 120 },
      });

      const ran = await handlers["code.shell"]({
        workspace,
        command: "pwd && echo hello",
        seconds: 10,
      });
      expect(ran.sandboxed).toBe(true);
      expect(ran.exit_code).toBe(0);
      expect(ran.output).toContain("hello");
      expect(seenBoxes).toHaveLength(1);
      expect(seenBoxes[0]?.folder).toBe(workspace);
      expect(seenBoxes[0]?.wholeFolder).toBe(true);

      const unboxed = await handlers["code.shell"]({
        workspace,
        command: "echo unboxed",
        unsandboxed: true,
        seconds: 10,
      });
      expect(unboxed.sandboxed).toBe(false);
      expect(unboxed.output.trim()).toBe("unboxed");
      expect(seenBoxes).toHaveLength(1);

      const loud = await handlers["code.shell"]({
        workspace,
        command: "printf '%0.sZ' $(seq 1 300)",
        unsandboxed: true,
        seconds: 10,
      });
      expect(loud.truncated).toBe(true);
      expect(loud.spilled_path).toMatch(/^\.atlas-code\/outputs\/shell-/);
      expect(readFileSync(join(workspace, loud.spilled_path ?? ""), "utf8")).toHaveLength(300);
    });

    it("refuses forbidden commands and box refusals, and enforces foreground timeouts", async () => {
      const refusedBox: JobBox = {
        around: () => ({ refused: "sandbox unavailable" }),
        holdsAll: false,
      };
      const { handlers } = makeRunner({ box: refusedBox });

      await expect(handlers["code.shell"]({ workspace, command: "sudo ls" })).rejects.toMatchObject(
        { code: "off_limits" },
      );

      await expect(
        handlers["code.shell"]({ workspace, command: "echo hi", unsandboxed: false }),
      ).rejects.toThrow(/sandbox unavailable/);

      const timedOut = await handlers["code.shell"]({
        workspace,
        command: "sleep 30",
        seconds: 1,
        unsandboxed: true,
      });
      expect(timedOut.timed_out).toBe(true);
      expect(timedOut.running).toBe(false);
      expect(timedOut.exit_code).toBeNull();
    });

    it("supports background jobs, shell_check pattern waits, shell_stop, and switched-off stop", async () => {
      const runner = makeRunner({ box: makePassThroughBox([]) });
      const { handlers, busy } = runner;

      const started = await handlers["code.shell"]({
        workspace,
        command: "echo ready; sleep 30",
        seconds: 5,
        background: true,
      });
      expect(started.running).toBe(true);
      expect(started.job_id).toEqual(expect.any(String));
      expect(started.output).toContain("ready");
      expect(busy()).toBe(true);

      const checked = await handlers["code.shell_check"]({
        job_id: started.job_id ?? "",
        seconds: 5,
        pattern: "ready",
      });
      expect(checked.running).toBe(true);
      expect(checked.output).toContain("ready");

      // Verify device asks wiring: code.read is refused when mac_commands is off,
      // while code.shell_stop is still allowed.
      const answer = answerer(() => [], handlers);
      await expect(
        answer({
          type: "ask",
          id: "1",
          method: "code.read",
          params: { workspace, path: "any.txt" },
        }),
      ).rejects.toMatchObject({ code: "switched_off" });

      const stopped = await answer({
        type: "ask",
        id: "2",
        method: "code.shell_stop",
        params: { job_id: started.job_id ?? "" },
      });
      expect(stopped).toMatchObject({ job_id: started.job_id, stopped: true });
      expect(busy()).toBe(false);
    });
  });

  describe("code.git_context and device wiring", () => {
    it("reads git branch, head, dirty status, and instruction files", async () => {
      const { handlers } = makeRunner();
      writeFileSync(join(workspace, "AGENTS.md"), "# Agent Rules\n");
      mkdirSync(join(workspace, ".claude"), { recursive: true });
      writeFileSync(join(workspace, ".claude", "CLAUDE.md"), "# Claude Rules\n");

      const nonGit = await handlers["code.git_context"]({ workspace });
      expect(nonGit.root).toBe(workspace);
      expect(nonGit.branch).toBeNull();
      expect(nonGit.head).toBeNull();
      expect(nonGit.dirty).toBe(false);
      expect(nonGit.instruction_files).toEqual({
        "AGENTS.md": "# Agent Rules\n",
        ".claude/CLAUDE.md": "# Claude Rules\n",
      });

      const gitEnv = {
        ...process.env,
        GIT_AUTHOR_NAME: "Test",
        GIT_AUTHOR_EMAIL: "test@example.com",
        GIT_COMMITTER_NAME: "Test",
        GIT_COMMITTER_EMAIL: "test@example.com",
      };
      execFileSync("git", ["init", "-b", "main"], { cwd: workspace, env: gitEnv });
      execFileSync("git", ["add", "AGENTS.md"], { cwd: workspace, env: gitEnv });
      execFileSync("git", ["commit", "-m", "initial"], { cwd: workspace, env: gitEnv });
      writeFileSync(join(workspace, "dirty.txt"), "changed\n");

      const ctx = await handlers["code.git_context"]({ workspace });
      expect(ctx.branch).toBe("main");
      expect(ctx.head).toMatch(/^[0-9a-f]{7,}$/);
      expect(ctx.dirty).toBe(true);
      expect(ctx.status_summary).toContain("dirty.txt");
    });

    it("maps all 15 code.* methods to mac_commands and wires them through localApps", () => {
      const methods: Array<keyof CodeToolHandlers> = [
        "code.read",
        "code.edit",
        "code.write",
        "code.grep",
        "code.glob",
        "code.shell",
        "code.shell_check",
        "code.shell_stop",
        "code.git_context",
        "code.git_status",
        "code.git_diff",
        "code.git_worktrees",
        "code.git_action",
        "code.script",
        "code.skills",
      ];
      for (const method of methods) {
        expect(isDeviceMethod(method)).toBe(true);
        expect(CONNECTOR_OF[method]).toBe("mac_commands");
      }

      const { handlers } = makeRunner();
      const wired = localApps(
        () => ({
          deviceId: "dev-1",
          connectors: ["mac_commands"],
          foldersOff: [],
          macRoute: false,
          glancesDefaulted: true,
        }),
        sandboxRoot,
        undefined,
        undefined,
        undefined,
        undefined,
        undefined,
        handlers,
      );
      for (const method of methods) {
        expect(typeof wired[method]).toBe("function");
      }
    });

    it("supports wholeFolder in both macOS and Linux JobBox profiles", () => {
      const macProfile = jobBoxProfile({
        folder: "/Users/dana/project",
        home: "/Users/dana",
        accountHome: "/Users/dana",
        atlasFolders: ["/Users/dana/.atlas"],
        programs: [],
        temp: "/private/var/folders/xy/T",
        ownTemp: "/private/tmp/atlas-code-123",
        agent: "atlas",
        wholeFolder: true,
      });
      expect(macProfile).toContain('(allow file-write* (subpath "/Users/dana/project")');

      const linuxArgs = linuxBoxArgs(
        {
          folder: "/home/dana/project",
          home: "/home/dana",
          accountHome: "/home/dana",
          atlasFolders: ["/home/dana/.atlas"],
          programs: [],
          ownTemp: "/tmp/atlas-code-123",
          agent: "atlas",
          path: "/usr/bin:/bin",
          wholeFolder: true,
        },
        { found: () => null, names: () => [] },
      );
      const bindIdx = linuxArgs.indexOf("--bind");
      expect(bindIdx).toBeGreaterThan(-1);
      expect(linuxArgs.slice(bindIdx, bindIdx + 3)).toEqual([
        "--bind",
        "/home/dana/project",
        "/home/dana/project",
      ]);
      expect(linuxArgs).not.toContain("/home/dana/project/repo");
    });
  });
});
