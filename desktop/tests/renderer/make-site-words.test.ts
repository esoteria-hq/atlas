// The words of `app/make/sites/` (FIX-SPEC-CODING-1 C1-R7): no string in the folder says coding,
// code, repo, repository, branch, PR, pull request, commit, merge, deploy, live, host, or the name of
// a coding agent. Identifiers (a card's `pull_request` field) are not strings and are not read; nor
// are strings that only name a module, a query key or an engine method (lower case with no space:
// `../../../api/coding-jobs`, `coding_job.work`), which no user sees. What a user sees is checked
// again on the drawn shelf and view (make-sites.test.tsx, make-site-view.test.tsx).
import { readFileSync } from "node:fs";
import { globSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { SITE_WORDS } from "../../src/renderer/app/make/sites/site-words";
import { BANNED } from "./make-sites-fixtures";

const FOLDER = join(__dirname, "..", "..", "src", "renderer", "app", "make", "sites");

/** Every string literal in a file: quoted and template, comments left out. */
function stringsOf(source: string): string[] {
  const code = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
  return [...code.matchAll(/"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`|'((?:[^'\\\n]|\\.)*)'/g)].map(
    (m) => m[1] ?? m[2] ?? m[3] ?? "",
  );
}

describe("the sites' words", () => {
  it("are C1-R7's, once each", () => {
    const words = Object.values(SITE_WORDS).map((w) => (typeof w === "function" ? w(2) : w));
    expect(new Set(words).size).toBe(words.length);
    expect(SITE_WORDS.files(1)).toBe("1 file changed");
    expect(SITE_WORDS.files(3)).toBe("3 files changed");
  });

  for (const file of globSync("*.{ts,tsx}", { cwd: FOLDER }))
    it(`${file} says none of the banned words in any string`, () => {
      for (const said of stringsOf(readFileSync(join(FOLDER, file), "utf8")))
        if (!/^[a-z0-9_.\-/:]*$/.test(said)) expect(said, `${file}: "${said}"`).not.toMatch(BANNED);
    });
});
