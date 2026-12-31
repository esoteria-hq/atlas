// The Canvas compiler (canvas/compile.mjs) instruments kit blocks with `__at` and `__block`.
import { spawnSync } from "node:child_process";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

const DESKTOP = resolve(__dirname, "..");

interface CompileResult {
  ok: boolean;
  module?: string;
  errors?: { line: number | null; column: number | null; message: string }[];
}

function compileSource(source: string): CompileResult {
  const run = spawnSync(process.execPath, [join(DESKTOP, "canvas/compile.mjs")], {
    input: `${JSON.stringify({ source })}\n`,
    encoding: "utf8",
  });
  if (run.error) throw run.error;
  if (run.status !== 0) {
    throw new Error(`compile.mjs exited ${run.status}: ${run.stderr}${run.stdout}`);
  }
  return JSON.parse(run.stdout.trim()) as CompileResult;
}

describe("canvas compiler placing transform", () => {
  it("preserves __at and __block on kit elements nested inside JSX attribute expressions", () => {
    const source = [
      'import { Button, Page, Section, Text } from "atlas/canvas";',
      "",
      "export default function Demo() {",
      "  return (",
      '    <Page title="Demo">',
      '      <Section heading="Open" actions={<Button label="Go" onClick={() => {}} />}>',
      "        <Text>Body</Text>",
      "      </Section>",
      '      <Section heading="Closed" actions={<Text>Inline</Text>} />',
      "    </Page>",
      "  );",
      "}",
      "",
    ].join("\n");

    const result = compileSource(source);
    expect(result.ok, JSON.stringify(result.errors)).toBe(true);
    expect(result.module).toMatch(/__block:\s*["']Section["']/);
    expect(result.module).toMatch(/__at:\s*["']6:7["']/);
    expect(result.module).toMatch(/__at:\s*["']9:7["']/);
    expect(result.module).toMatch(/__block:\s*["']Button["']/);
    expect(result.module).toMatch(/__at:\s*["']6:40["']/);
    expect(result.module).toMatch(/__at:\s*["']9:42["']/);
  });
});
