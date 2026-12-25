// Unit and integration tests for Desktop's sandboxed `code.script` (Code Mode) handler.
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  type CodeToolsOptions,
  type CodeToolsPorts,
  localCodeTools,
  type LocalCodeTools,
} from "../../src/main/code-tools";
import { createScriptOps } from "../../src/main/code-tools/script-ops";
import type { BoxedJob, JobBox } from "../../src/main/coding-jobs/job-box";
import { stopTree } from "../../src/main/mac-commands/shell";

const WINDOWS = process.platform === "win32";

function platformShell(command: string): { program: string; args: string[] } {
  return WINDOWS
    ? { program: process.env["COMSPEC"] || "cmd.exe", args: ["/d", "/c", command] }
    : { program: "/bin/sh", args: ["-c", command] };
}

function makePassThroughBox(seen: BoxedJob[]): JobBox {
  return {
    around: (job) => {
      seen.push(job);
      if (WINDOWS) {
        return {
          program: process.execPath,
          args: [
            "-e",
            "const { spawnSync } = require('node:child_process'); const r = spawnSync(process.argv[1], process.argv.slice(2), { stdio: 'inherit' }); process.exit(r.status ?? 1);",
          ],
        };
      }
      return { program: "/usr/bin/env", args: ["--"] };
    },
    holdsAll: false,
  };
}

describe("Atlas Code code.script (Code Mode)", () => {
  let sandboxRoot = "";
  let workspace = "";
  const runners: LocalCodeTools[] = [];

  beforeEach(() => {
    sandboxRoot = realpathSync(mkdtempSync(join(tmpdir(), "atlas-code-script-")));
    workspace = join(sandboxRoot, "workspace");
    mkdirSync(workspace, { recursive: true });
  });

  afterEach(() => {
    for (const runner of runners.splice(0)) {
      runner.stopAll();
    }
    rmSync(sandboxRoot, { recursive: true, force: true });
  });

  function makeRunner(overrides?: { options?: CodeToolsOptions }): LocalCodeTools {
    const seen: BoxedJob[] = [];
    const ports: CodeToolsPorts = {
      home: sandboxRoot,
      env: { PATH: process.env["PATH"] ?? "/usr/bin:/bin", HOME: sandboxRoot },
      shell: platformShell,
      boxShell: platformShell,
      box: makePassThroughBox(seen),
      stop: stopTree(process.platform),
      ...(overrides?.options !== undefined && { options: overrides.options }),
    };
    const made = localCodeTools(ports);
    runners.push(made);
    return made;
  }

  it("isolates the VM sandbox from process, require, fs, eval, and Function", async () => {
    const { handlers } = makeRunner();
    const res = await handlers["code.script"]({
      workspace,
      allow_mutations: false,
      seconds: 10,
      code: `
        const checks = {
          hasProcess: typeof process !== "undefined",
          hasRequire: typeof require !== "undefined",
          hasFs: typeof fs !== "undefined",
          evalBlocked: false,
          fnBlocked: false,
          promiseCtorBlocked: false,
        };
        try { eval("1 + 1"); } catch { checks.evalBlocked = true; }
        try { new Function("return 1")(); } catch { checks.fnBlocked = true; }
        try {
          const p = glob();
          try {
            p.constructor.constructor("return process")();
          } finally {
            await p;
          }
        } catch {
          checks.promiseCtorBlocked = true;
        }
        return checks;
      `,
    });

    expect(res.ok).toBe(true);
    expect(res.error).toBeNull();
    expect(JSON.parse(res.output)).toEqual({
      hasProcess: false,
      hasRequire: false,
      hasFs: false,
      evalBlocked: true,
      fnBlocked: true,
      promiseCtorBlocked: true,
    });
  });

  it("batches multi-call glob, grep, read, and console.log with no premature truncation", async () => {
    writeFileSync(join(workspace, "a.ts"), "export const KEY = 'alpha';\n", "utf8");
    const bigLines = Array.from({ length: 80 }, (_, i) => `line-${i} ${"x".repeat(40)}`);
    bigLines.push("NEEDLE_END=99");
    writeFileSync(join(workspace, "big.txt"), `${bigLines.join("\n")}\n`, "utf8");

    // Use a tiny final maxInlineChars (400) to prove internal read (4,000+ chars) is intact.
    const { handlers } = makeRunner({ options: { maxInlineChars: 400 } });

    const res = await handlers["code.script"]({
      workspace,
      allow_mutations: false,
      seconds: 15,
      code: `
        const files = await glob();
        const matches = await grep("KEY");
        const doc = await read("big.txt");
        const needle = doc.content.split("\\n").find((l) => l.includes("NEEDLE_END"));
        console.log("files=" + files.total_files);
        return { matchCount: matches.total_matches, docLen: doc.content.length, needle };
      `,
    });

    expect(res.ok).toBe(true);
    expect(res.mutated).toBe(false);
    expect(res.tool_calls).toBe(3);
    expect(res.truncated).toBe(false);
    expect(res.spilled_path).toBeNull();
    expect(res.output).toContain("files=2");
    expect(res.output).toContain("NEEDLE_END=99");

    // Returning > maxInlineChars spills once at the return boundary.
    const spilledRes = await handlers["code.script"]({
      workspace,
      allow_mutations: false,
      seconds: 10,
      code: `return "Z".repeat(1200);`,
    });
    expect(spilledRes.ok).toBe(true);
    expect(spilledRes.truncated).toBe(true);
    expect(spilledRes.spilled_path).toMatch(/^\.atlas-code\/outputs\/script-/);
    const fullSpilled = readFileSync(join(workspace, spilledRes.spilled_path as string), "utf8");
    expect(fullSpilled.length).toBe(1200);
  });

  it("enforces read-only vs mutating gating and always refuses forbidden shell commands", async () => {
    writeFileSync(join(workspace, "doc.txt"), "hello\n", "utf8");
    const { handlers } = makeRunner();

    const roRes = await handlers["code.script"]({
      workspace,
      allow_mutations: false,
      seconds: 15,
      code: `
        const out = {};
        try { await write("new.txt", "x"); out.write = "ok"; } catch (e) { out.write = e.message; }
        try { await edit("doc.txt", { old_string: "hello", new_string: "bye" }); out.edit = "ok"; } catch (e) { out.edit = e.message; }
        try { await shell("touch bad.txt"); out.shellMut = "ok"; } catch (e) { out.shellMut = e.message; }
        const roShell = await shell("echo allowed-ro");
        out.shellRo = roShell.output.trim();
        return out;
      `,
    });

    expect(roRes.ok).toBe(true);
    expect(roRes.mutated).toBe(false);
    const parsedRo = JSON.parse(roRes.output) as Record<string, string>;
    expect(parsedRo["write"]).toContain("allow_mutations=false");
    expect(parsedRo["edit"]).toContain("allow_mutations=false");
    expect(parsedRo["shellMut"]).toContain("allow_mutations=false");
    expect(parsedRo["shellRo"]).toBe("allowed-ro");
    expect(existsSync(join(workspace, "new.txt"))).toBe(false);
    expect(existsSync(join(workspace, "bad.txt"))).toBe(false);

    // Mutating mode allows write + edit and sets mutated: true.
    const mutRes = await handlers["code.script"]({
      workspace,
      allow_mutations: true,
      seconds: 15,
      code: `
        await write("created.txt", "created!\\n");
        await edit("doc.txt", { old_string: "hello", new_string: "updated" });
        return "mutated";
      `,
    });
    expect(mutRes.ok).toBe(true);
    expect(mutRes.mutated).toBe(true);
    expect(readFileSync(join(workspace, "created.txt"), "utf8")).toBe("created!\n");
    expect(readFileSync(join(workspace, "doc.txt"), "utf8")).toBe("updated\n");

    // Forbidden shell commands are ALWAYS refused even with allow_mutations: true.
    const forbRes = await handlers["code.script"]({
      workspace,
      allow_mutations: true,
      seconds: 10,
      code: `await shell("curl https://example.com");`,
    });
    expect(forbRes.ok).toBe(false);
    expect(forbRes.error?.toLowerCase()).toContain("refused");
  });

  it("enforces timeout on hanging async scripts", async () => {
    const { handlers } = makeRunner();
    const res = await handlers["code.script"]({
      workspace,
      allow_mutations: false,
      seconds: 1,
      code: `await new Promise(() => {});`,
    });
    expect(res.ok).toBe(false);
    expect(res.timed_out).toBe(true);
    expect(res.error?.toLowerCase()).toContain("timed out");
  });

  it("streams live progress lines for console.log, tools.* calls, and nested shell output", async () => {
    writeFileSync(join(workspace, "item.ts"), "export const X = 42;\n", "utf8");
    const streamed: string[] = [];
    const seen: BoxedJob[] = [];
    const ops = createScriptOps({
      env: { PATH: process.env["PATH"] ?? "/usr/bin:/bin", HOME: sandboxRoot },
      shell: platformShell,
      boxShell: platformShell,
      box: makePassThroughBox(seen),
      stop: stopTree(process.platform),
      maxInlineChars: 16_000,
      onOutput: (chunk, meta) => {
        expect(meta.workspace).toBe(workspace);
        streamed.push(chunk);
      },
    });
    runners.push({
      handlers: {} as LocalCodeTools["handlers"],
      busy: ops.busy,
      stopAll: ops.stopAll,
    });

    const res = await ops.handlers["code.script"]({
      workspace,
      allow_mutations: false,
      seconds: 15,
      code: `
        console.log("desktop-step-1");
        await tools.glob("*.ts");
        await tools.read("item.ts");
        await tools.shell("echo desktop-shell-live");
        console.log("desktop-step-2");
        return "finished";
      `,
    });

    expect(res.ok).toBe(true);
    const joined = streamed.join("");
    expect(joined).toContain("desktop-step-1");
    expect(joined).toContain("glob");
    expect(joined).toContain("read");
    expect(joined).toContain("item.ts");
    expect(joined).toContain("desktop-shell-live");
    expect(joined).toContain("desktop-step-2");
    expect(joined.indexOf("desktop-step-1")).toBeLessThan(joined.indexOf("item.ts"));
    expect(joined.indexOf("item.ts")).toBeLessThan(joined.indexOf("desktop-step-2"));
  });
});
