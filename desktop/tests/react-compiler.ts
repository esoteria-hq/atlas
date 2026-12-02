// Every renderer file compiles under React's compiler: a component or hook it can't compile is
// left out without a build error and redraws more than it should, and lint misses most of these.
// Compiling them all is one file's longest work, so PARTS test files (react-compiler-<n>.test.ts)
// each take every PARTS-th file, and run on separate workers and shards.
import { transformAsync } from "@babel/core";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const PARTS = 3;
const TESTS = new URL(".", import.meta.url).pathname;
const RENDERER = new URL("../src/renderer/", import.meta.url).pathname;
const COMPILER = new URL("../node_modules/babel-plugin-react-compiler", import.meta.url).pathname;

const FILES = readdirSync(RENDERER, { recursive: true, encoding: "utf8" })
  .filter((file) => /\.tsx?$/.test(file) && !file.endsWith(".d.ts"))
  .sort();

/** What to write instead, for the compiler's most common refusals. */
const FIXES: [RegExp, string][] = [
  [
    /TryStatement|ThrowStatement inside of try|value blocks .* within a try/,
    "await `attempt(promise)` from lib/attempt.ts and act on its `ok` after it, instead of try/catch/finally",
  ],
  [/spread syntax for hook arguments/, "pass the hook's arguments by name, not spread"],
  [/Import expressions/, "load the module outside the component (a module-level loader)"],
  [/\?\?= operators/, "write `x = x ?? value`"],
  [/empty test in ForStatement/, "give the loop a condition (`while`)"],
];

interface Refusal {
  line: number | null;
  reason: string;
}

type CompilerEvent = {
  kind: string;
  fnLoc?: { start?: { line?: number } } | null;
  detail?: { reason?: string; options?: { reason?: string }; loc?: { start?: { line?: number } } };
  data?: string;
};

/** The functions React's compiler refused in `file`, each with its line and reason. */
async function refusals(file: string): Promise<Refusal[]> {
  const path = join(RENDERER, file);
  const events: CompilerEvent[] = [];
  await transformAsync(readFileSync(path, "utf8"), {
    filename: path,
    babelrc: false,
    configFile: false,
    parserOpts: { plugins: ["typescript", "jsx"] },
    plugins: [
      [
        COMPILER,
        {
          panicThreshold: "none",
          logger: { logEvent: (_: string, e: CompilerEvent) => events.push(e) },
        },
      ],
    ],
  });
  return events
    .filter((e) => e.kind === "CompileError" || e.kind === "PipelineError")
    .map((e) => ({
      line: e.detail?.loc?.start?.line ?? e.fnLoc?.start?.line ?? null,
      reason: e.detail?.reason ?? e.detail?.options?.reason ?? e.data ?? e.kind,
    }));
}

const said = ({ line, reason }: Refusal, file: string) => {
  const fix = FIXES.find(([pattern]) => pattern.test(reason))?.[1];
  return `${file}:${line ?? "?"} ${reason}${fix ? `: ${fix}` : ""}`;
};

/** The test of part `part` (1 to PARTS): every PARTS-th renderer file from its own. */
export function compilesPart(part: number) {
  describe("React's compiler", () => {
    it("has its parts, one test file each, so together they take every renderer file", () => {
      const parts = readdirSync(TESTS).filter((name) =>
        /^react-compiler-\d+\.test\.ts$/.test(name),
      );
      expect(parts.sort()).toEqual(
        Array.from({ length: PARTS }, (_, i) => `react-compiler-${i + 1}.test.ts`),
      );
    });

    const mine = FILES.filter((_, index) => index % PARTS === part - 1);
    it.each(mine)("compiles every component and hook in %s", async (file) => {
      const refused = await refusals(file);
      expect(refused.map((refusal) => said(refusal, file))).toEqual([]);
    });
  });
}
