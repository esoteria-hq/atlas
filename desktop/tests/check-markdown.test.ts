// The Markdown check (scripts/check-markdown.mjs) on a planted tree: trailing spaces inside a code
// block `bun fmt` can't format, which Prettier stripped, fail at their lines; a clean file passes.
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { expect, it } from "vitest";

const desktop = resolve(__dirname, "..");

function checkMarkdown(files: Record<string, string>) {
  const root = mkdtempSync(join(tmpdir(), "check-markdown-"));
  for (const [path, text] of Object.entries(files)) {
    mkdirSync(join(root, path, ".."), { recursive: true });
    writeFileSync(join(root, path), text);
  }
  return spawnSync(
    process.execPath,
    [join(desktop, "scripts/check-markdown.mjs"), "--root", root],
    {
      encoding: "utf8",
    },
  );
}

// Prettier 3.9.9 changed lines 4, 5, 9 and 13 of this file; `bun fmt` changes only line 9, the
// code block it can parse and format.
const PLANTED = [
  "# t",
  "",
  "```js",
  "foo( {  ",
  "  bar ",
  "```",
  "",
  "```js",
  "const a = 1;  ",
  "```",
  "",
  "```text",
  "x  ",
  "```",
  "",
].join("\n");

it("fails each line Prettier stripped trailing spaces from", () => {
  const run = checkMarkdown({ "notes/a.md": PLANTED });

  expect(run.status).toBe(1);
  const file = join("notes", "a.md");
  expect(run.stderr.match(/notes[\\/]a\.md:\d+/g)).toEqual([
    `${file}:4`,
    `${file}:5`,
    `${file}:9`,
    `${file}:13`,
  ]);
});

it("passes Markdown without trailing whitespace, and leaves the packages alone", () => {
  const run = checkMarkdown({
    "README.md": "# t\n\n```text\nx\n```\n",
    "node_modules/pkg/README.md": PLANTED,
  });

  expect(run.status).toBe(0);
});
