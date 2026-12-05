// The words a spoken press is answered with are typed once, in shared/heard-words.ts, so the
// capsule and the window say the same sentence (FIX-SPEC-QUEUE batch 3; P-R205).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { describe, expect, it } from "vitest";
import { CARD_CHANGED, NEEDS_A_CLICK } from "../../src/shared/heard-words";

const SRC = join(__dirname, "../../src");

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !name.endsWith("generated.ts") ? [path] : [];
  });
}

describe("the words a spoken press is answered with", () => {
  it.each([NEEDS_A_CLICK, CARD_CHANGED])("“%s” is typed in heard-words.ts alone", (words) => {
    const typed = sources(SRC)
      .filter((path) =>
        // In code, not in a comment that quotes it.
        readFileSync(path, "utf8")
          .split("\n")
          .some((line) => !/^\s*(\/\/|\/?\*)/.test(line) && line.includes(`"${words}"`)),
      )
      .map((path) => relative(SRC, path).split(sep).join("/"));
    expect(typed).toEqual(["shared/heard-words.ts"]);
  });
});
