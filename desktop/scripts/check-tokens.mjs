#!/usr/bin/env node
// Keeps the renderer's corners and type sizes on the theme's scale (app/main-window.css).
// Fails (exit 1, one file:line per hit) on a corner rounded-[Npx] whose N is off the scale
// (4, 6, 10, 14, 16, 18), and on a size the theme already names: text-[0.9375rem] is text-row,
// text-[12px] and text-[0.75rem] are text-faint; and on a literal outline shadow
// (shadow-[0_0_0_1px...]): surfaces use the theme's shadows (--shadow-raise, --shadow-card,
// --shadow-line and the rest in app/main-window.css). The shadow tokens are a closed set (R44):
// a --shadow-* defined in app/main-window.css that is not one of SHADOWS fails, and so does any
// shadow-[...] arbitrary value with a px length that is not inset (an inset hairline is a field's
// edge, not a surface). Part of `bun run lint`.
// Usage: node scripts/check-tokens.mjs (from desktop/ or the repo root).
/* global console, process */
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const desktop = join(dirname(fileURLToPath(import.meta.url)), "..");
const root = join(desktop, "src", "renderer");
const RADII = new Set([4, 6, 10, 14, 16, 18]);
const SIZES = new Map([
  ["0.9375rem", "text-row"],
  ["12px", "text-faint"],
  ["0.75rem", "text-faint"],
]);
// rounded-[9px], rounded-t-[9px], rounded-tl-[9px]; a variant prefix (hover:, [&>x]:) may come first.
const CORNER =
  /(?<![\w-])rounded(?:-(?:t|r|b|l|s|e|tl|tr|br|bl|ss|se|es|ee))?-\[(\d+(?:\.\d+)?)px\]/g;
const SIZE = /(?<![\w-])text-\[([^\]\s]+)\]/g;
// A literal outline shadow; the two style sheets that define the tokens are not .ts files.
const SHADOW = /shadow-\[0_0_0_1px/g;
// Every shadow-[...] arbitrary value; one with a px length fails unless each of its parts is inset.
const ARBITRARY = /(?<![\w-])shadow-\[([^\]\s]+)\]/g;
const insetOnly = (value) => value.split(/,(?![^(]*\))/).every((part) => part.startsWith("inset"));
// The nine shadow tokens (FIX-SPEC-R5 R44).
const SHADOWS = new Set([
  "lift",
  "pop",
  "sheet",
  "raise",
  "card",
  "line",
  "edge",
  "ask",
  "ask-lit",
]);

// Main's own files, merged in at B1 and not restyled (merge rule: main's code is listed for Vivek,
// V57, not fixed by the FE pass). Each is held to the hits it came with: one more fails.
const MAIN_AS_IS = new Map([
  ["src/renderer/app/files/CanvasFrame.tsx", 6],
  ["src/renderer/app/home/ConnectMail.tsx", 1],
  ["src/renderer/app/session/CloudComputerEntry.tsx", 1],
  ["src/renderer/components/mark.tsx", 2],
]);

function* files(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* files(path);
    else if (/\.tsx?$/.test(entry.name) && !/\.d\.ts$/.test(entry.name)) yield path;
  }
}

const hits = [];
for (const path of files(root)) {
  const lines = readFileSync(path, "utf8").split("\n");
  lines.forEach((line, i) => {
    const at = `${relative(desktop, path)}:${i + 1}`;
    for (const m of line.matchAll(CORNER)) {
      if (!RADII.has(Number(m[1])))
        hits.push(`${at}  ${m[0]} is off the corner scale (4, 6, 10, 14, 16, 18 px)`);
    }
    for (const m of line.matchAll(SHADOW)) {
      hits.push(`${at}  ${m[0]}... is a literal surface: use a --shadow-* token`);
    }
    for (const m of line.matchAll(ARBITRARY)) {
      if (m[1].startsWith("0_0_0_1px")) continue; // said once, above
      if (/\dpx/.test(m[1]) && !insetOnly(m[1]))
        hits.push(`${at}  ${m[0]} is a shadow off the nine tokens: use a --shadow-* token`);
    }
    for (const m of line.matchAll(SIZE)) {
      const token = SIZES.get(m[1]);
      if (token) hits.push(`${at}  ${m[0]} is ${token}`);
    }
  });
}

// The theme defines the nine and no tenth.
const theme = join(root, "app", "main-window.css");
readFileSync(theme, "utf8")
  .split("\n")
  .forEach((line, i) => {
    for (const m of line.matchAll(/--shadow-([\w-]+)\s*:/g)) {
      if (!SHADOWS.has(m[1]))
        hits.push(
          `${relative(desktop, theme)}:${i + 1}  --shadow-${m[1]} is not one of the nine shadow tokens`,
        );
    }
  });

const fileOf = (hit) => hit.slice(0, hit.indexOf(":"));
const counts = new Map();
for (const hit of hits) counts.set(fileOf(hit), (counts.get(fileOf(hit)) ?? 0) + 1);
for (const [file, allowed] of MAIN_AS_IS) {
  const found = counts.get(file) ?? 0;
  if (found === allowed) {
    for (let i = hits.length - 1; i >= 0; i--) if (fileOf(hits[i]) === file) hits.splice(i, 1);
  } else if (found < allowed)
    hits.push(`${file}  holds ${found} of main's ${allowed} known hits: lower its count here`);
}

if (hits.length) {
  console.error(`check-tokens: ${hits.length} off the theme's scale\n${hits.join("\n")}`);
  process.exit(1);
}
console.log("check-tokens: corners, sizes and surfaces on the scale");
