// data-modeling lint rules fail loudly when their budget file is missing or malformed.
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it } from "vitest";

const DESKTOP = fileURLToPath(new URL("..", import.meta.url));
const tempDirs: string[] = [];

interface LintDiagnostic {
  code: string;
  message: string;
}

function makeTempDir(): string {
  const dir = mkdtempSync(join(tmpdir(), "atlas-data-modeling-lint-"));
  tempDirs.push(dir);
  return dir;
}

function runDataModelingLint(countsPath: string, code: string): LintDiagnostic[] {
  const dir = makeTempDir();
  const configPath = join(dir, "oxlint.json");
  const config = {
    jsPlugins: [join(DESKTOP, "lint/data-modeling.mjs")],
    rules: {
      "data-modeling/no-optional-bag": ["error", { counts: countsPath }],
      "data-modeling/no-shadow-wire-types": ["error", { counts: countsPath }],
    },
  };
  writeFileSync(configPath, JSON.stringify(config), "utf8");
  const run = spawnSync(
    process.execPath,
    [
      "lint",
      "--no-script",
      "--no-type-aware",
      "-c",
      configPath,
      "--stdin",
      "--stdin-filename",
      "src/main/probe.ts",
      "--format",
      "json",
    ],
    { cwd: DESKTOP, input: code, encoding: "utf8" },
  );
  if (run.error) throw run.error;
  if (!run.stdout.startsWith("{")) {
    throw new Error(`bun lint said: ${run.stdout}${run.stderr}`);
  }
  const parsed = JSON.parse(run.stdout) as { diagnostics: LintDiagnostic[] };
  return parsed.diagnostics;
}

afterEach(() => {
  for (const dir of tempDirs.splice(0)) {
    rmSync(dir, { recursive: true, force: true });
  }
});

describe("data-modeling lint budget validation", () => {
  it("reports a shape error from both rules when the budget file is missing", () => {
    const missing = join(makeTempDir(), "missing-data-modeling.json");
    const diagnostics = runDataModelingLint(missing, "export const ok = 1;\n");
    const codes = diagnostics.map((d) => d.code).sort();
    expect(codes).toEqual([
      "data-modeling(no-optional-bag)",
      "data-modeling(no-shadow-wire-types)",
    ]);
    for (const diagnostic of diagnostics) {
      expect(diagnostic.message).toContain("data-modeling.json is not the shape lint reads");
    }
  });

  it("reports a shape error when the budget file contains malformed JSON", () => {
    const malformed = join(makeTempDir(), "malformed.json");
    writeFileSync(malformed, "{not valid json", "utf8");
    const diagnostics = runDataModelingLint(malformed, "export const ok = 1;\n");
    const codes = diagnostics.map((d) => d.code).sort();
    expect(codes).toEqual([
      "data-modeling(no-optional-bag)",
      "data-modeling(no-shadow-wire-types)",
    ]);
  });

  it("reports a shape error when a budget count is invalid", () => {
    const invalid = join(makeTempDir(), "invalid.json");
    writeFileSync(
      invalid,
      JSON.stringify({
        about: "invalid count",
        optionalBags: { "src/main/probe.ts": 0 },
        shadowWireTypes: {},
      }),
      "utf8",
    );
    const diagnostics = runDataModelingLint(invalid, "export const ok = 1;\n");
    const codes = diagnostics.map((d) => d.code).sort();
    expect(codes).toEqual([
      "data-modeling(no-optional-bag)",
      "data-modeling(no-shadow-wire-types)",
    ]);
  });

  it("passes clean code when the budget file has a valid shape", () => {
    const valid = join(makeTempDir(), "valid.json");
    writeFileSync(
      valid,
      JSON.stringify({ about: "ok", optionalBags: {}, shadowWireTypes: {} }),
      "utf8",
    );
    const diagnostics = runDataModelingLint(valid, "export const ok = 1;\n");
    expect(diagnostics).toEqual([]);
  });
});
