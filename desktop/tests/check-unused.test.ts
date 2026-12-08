import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { orphanFiles, unusedAddedExports } from "../scripts/check-unused";

const temps: string[] = [];

function makeDesktop(files: Record<string, string>): string {
  const root = mkdtempSync(join(tmpdir(), "atlas-unused-"));
  temps.push(root);
  for (const [rel, text] of Object.entries(files)) {
    const file = join(root, rel);
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, text);
  }
  return root;
}

afterEach(() => {
  while (temps.length) {
    const dir = temps.pop();
    if (dir) rmSync(dir, { recursive: true, force: true });
  }
});

describe("desktop dead-code checks", () => {
  it("flags an unimported file under src/ while keeping entrypoints, pages and augmentations", () => {
    const root = makeDesktop({
      "src/main/index.ts": 'import { helper } from "./helper";\nexport const x = helper();\n',
      "src/main/helper.ts": "export const helper = () => 1;\n",
      "src/main/orphan.ts": "export const dead = 2;\n",
      "src/renderer/app/home/page.ts": "export const page = 'home';\n",
      "src/preload/edges/website.ts": 'declare module "../bridge" { interface X { a?: 1 } }\n',
    });

    expect(orphanFiles(root)).toEqual([
      "desktop/src/main/orphan.ts:1: file is not imported anywhere: wire it in or delete it",
    ]);
  });

  it("flags a newly added unused export while allowing pre-existing and imported exports", () => {
    const oldHelper = "export const kept = () => 1;\n";
    const newHelper =
      oldHelper + "export const usedNow = () => 2;\nexport const deadNow = () => 3;\n";
    const root = makeDesktop({
      "src/main/index.ts": 'import { usedNow } from "./helper";\nexport const v = usedNow();\n',
      "src/main/helper.ts": newHelper,
    });

    const found = unusedAddedExports(root, ["desktop/src/main/helper.ts"], (rel) =>
      rel === "desktop/src/main/helper.ts" ? oldHelper : "",
    );
    expect(found).toEqual([
      "desktop/src/main/helper.ts:3: export `deadNow` is not imported anywhere: " +
        "import it, drop `export`, or delete it",
    ]);
  });
});
