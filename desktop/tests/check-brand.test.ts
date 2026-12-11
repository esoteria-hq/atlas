// The brand check (scripts/check-brand.mjs) run on a planted source tree (`--src`).
import { spawnSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { expect, it } from "vitest";

const desktop = resolve(__dirname, "..");

function checkBrand(files: Record<string, string>) {
  const src = mkdtempSync(join(tmpdir(), "check-brand-"));
  const renderer = join(src, "renderer");
  mkdirSync(join(renderer, "app"), { recursive: true });
  mkdirSync(join(renderer, "assets/brand"), { recursive: true });
  copyFileSync(
    join(desktop, "src/renderer/app/main-window.css"),
    join(renderer, "app/main-window.css"),
  );
  for (const [path, text] of Object.entries(files)) {
    mkdirSync(dirname(join(renderer, path)), { recursive: true });
    writeFileSync(join(renderer, path), text);
  }
  const run = spawnSync(
    process.execPath,
    [join(desktop, "scripts/check-brand.mjs"), "--src", src],
    {
      encoding: "utf8",
    },
  );
  return { passed: run.status === 0, said: run.stderr + run.stdout };
}

it("passes a colour said only in a trailing comment", () => {
  const { passed, said } = checkBrand({
    "app/Planted.tsx": 'export const sent = "Sent"; // main #285\n',
  });
  expect(said).toContain("on brand");
  expect(passed).toBe(true);
});

it("passes an em dash said only in a trailing comment, line or block", () => {
  const { passed, said } = checkBrand({
    "app/Planted.tsx": [
      'export const sent = "Sent"; // sent — or queued',
      'export const kept = "Kept"; /* kept — for now */',
      "",
    ].join("\n"),
  });
  expect(said).toContain("on brand");
  expect(passed).toBe(true);
});

it("passes a Finder note (.DS_Store) in the brand folder", () => {
  const { passed, said } = checkBrand({ "assets/brand/.DS_Store": "Bud1" });
  expect(said).toContain("on brand");
  expect(passed).toBe(true);
});

it("still fails an off-brand colour in code with a comment after it", () => {
  const { passed, said } = checkBrand({
    "app/Planted.tsx": 'export const fill = "#228855"; // main #285\n',
  });
  expect(passed).toBe(false);
  expect(said).toContain("#228855 is a retired hue");
});

it("fails on banned v6.6 hex tokens like warm ivory and legacy cobalt", () => {
  for (const hex of ["#f4efea", "#2440ff", "#e8a838", "#15803d"]) {
    const { passed, said } = checkBrand({
      "app/Planted.tsx": `export const fill = "${hex}";\n`,
    });
    expect(passed, hex).toBe(false);
    expect(said, hex).toContain(`${hex} is a banned brand token`);
  }
});

it("fails the warning colour read through its variable in a file the allow list doesn't name", () => {
  const { passed, said } = checkBrand({
    "app/planted.css": ".planted { color: var(--color-warn); }\n",
  });
  expect(passed).toBe(false);
  expect(said).toMatch(/meaning\trenderer\/app\/planted\.css:1\t1 in renderer\/app\/planted\.css/);
});

it("still fails an em dash in a string with a comment after it", () => {
  const { passed, said } = checkBrand({
    "app/Planted.tsx": 'export const said = "Sent — queued"; // a note\n',
  });
  expect(passed).toBe(false);
  expect(said).toMatch(/words\trenderer\/app\/Planted\.tsx:1\tem dash/);
});

it("passes an image the kit lists in the brand folder", () => {
  const { passed, said } = checkBrand({ "assets/brand/app-icon.png": "png" });
  expect(said).toContain("on brand");
  expect(passed).toBe(true);
});

it("fails when dark ink-3 drops below 4.5:1 on elevated dark fills", () => {
  const realCss = readFileSync(join(desktop, "src/renderer/app/main-window.css"), "utf8");
  const darkAt = realCss.indexOf(':root[data-theme="dark"]');
  const broken =
    realCss.slice(0, darkAt) +
    realCss.slice(darkAt).replace(/--color-ink-3:\s*#[0-9a-fA-F]{6};/, "--color-ink-3: #6e6b76;");
  const { passed, said } = checkBrand({ "app/main-window.css": broken });
  expect(passed).toBe(false);
  expect(said).toMatch(/contrast\trenderer\/app\/main-window\.css\tdark ink-3/);
});

it("fails when obsidian bubble-user-ink drops below 4.5:1 on bubble-user", () => {
  const realCss = readFileSync(join(desktop, "src/renderer/app/main-window.css"), "utf8");
  const obsidianAt = realCss.indexOf(':root[data-theme="dark"][data-theme-variant="obsidian"]');
  expect(obsidianAt).toBeGreaterThan(-1);
  const broken =
    realCss.slice(0, obsidianAt) +
    realCss
      .slice(obsidianAt)
      .replace(/--color-bubble-user-ink:\s*#[0-9a-fA-F]{6};/, "--color-bubble-user-ink: #68686d;");
  const { passed, said } = checkBrand({ "app/main-window.css": broken });
  expect(passed).toBe(false);
  expect(said).toMatch(/contrast\trenderer\/app\/main-window\.css\tobsidian bubble-user-ink/);
});

it("fails when a dark theme overrides a checked token with a non-hex value", () => {
  const realCss = readFileSync(join(desktop, "src/renderer/app/main-window.css"), "utf8");
  const darkAt = realCss.indexOf(':root[data-theme="dark"]');
  const broken =
    realCss.slice(0, darkAt) +
    realCss
      .slice(darkAt)
      .replace(
        /--color-well:\s*#[0-9a-fA-F]{6};/,
        "--color-well: color-mix(in srgb, #09090d 50%, #131319);",
      );
  const { passed, said } = checkBrand({ "app/main-window.css": broken });
  expect(passed).toBe(false);
  expect(said).toMatch(/contrast\trenderer\/app\/main-window\.css\tdark missing ink-3 or well/);
});
