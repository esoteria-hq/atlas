#!/usr/bin/env node
// Fails on trailing whitespace in the desktop's Markdown. `bun fmt` leaves it inside a code block it
// can't format (an unknown language, or code that doesn't parse), where Prettier stripped it, so
// this check holds what Prettier held. Part of `bun run lint`.
//   node scripts/check-markdown.mjs [--root <dir>]
/* global console, process */
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const at = process.argv.indexOf("--root");
const root = at > 0 ? process.argv[at + 1] : join(dirname(fileURLToPath(import.meta.url)), "..");
// What desktop/.gitignore leaves out, and the packages.
const SKIPPED = new Set(["node_modules", "out", "dist", ".vite", ".build", "bin", "obj"]);

function* markdown(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (!SKIPPED.has(entry.name)) yield* markdown(join(dir, entry.name));
    } else if (entry.name.endsWith(".md")) yield join(dir, entry.name);
  }
}

const found = [];
for (const file of markdown(root)) {
  readFileSync(file, "utf8")
    .split("\n")
    .forEach((line, index) => {
      if (/[ \t]+\r?$/.test(line)) found.push(`${relative(root, file)}:${index + 1}`);
    });
}
if (found.length) {
  console.error(
    "check-markdown: trailing whitespace (delete it; a line break in prose is a blank line):",
  );
  for (const place of found) console.error(`  ${place}`);
  process.exit(1);
}
console.log("check-markdown: no trailing whitespace");
