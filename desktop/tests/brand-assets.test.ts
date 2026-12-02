// V-R10 and V-R13 (audit/FIX-SPEC-VISUAL.md): every brand image the app ships is the brand kit's
// own file, byte for byte. scripts/brand-kit.json names each one and the kit file it came from;
// the kit itself lives outside the repo, so its hash is kept there and checked here, and
// `node scripts/check-brand.mjs --kit <brand-assets>` checks the manifest against the kit.
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { expect, it } from "vitest";

const desktop = resolve(__dirname, "..");
const manifest = JSON.parse(readFileSync(join(desktop, "scripts", "brand-kit.json"), "utf8")) as {
  files: Record<string, { kit: string; sha256: string }>;
  own: Record<string, string>;
};
const sha = (path: string) => createHash("sha256").update(readFileSync(path)).digest("hex");

it("ships each brand image as the kit's file, byte for byte", () => {
  const off = Object.entries(manifest.files)
    .filter(
      ([shipped, { sha256 }]) =>
        !existsSync(join(desktop, shipped)) || sha(join(desktop, shipped)) !== sha256,
    )
    .map(([shipped]) => shipped);
  expect(off).toEqual([]);
});

it("lists every file in the brand folder", () => {
  const folder = join(desktop, "src/renderer/assets/brand");
  const unlisted = readdirSync(folder)
    .filter((name) => !/ \d\./.test(name) && !name.startsWith("."))
    .map((name) => `src/renderer/assets/brand/${name}`)
    .filter((shipped) => !manifest.files[shipped] && !manifest.own[shipped]);
  expect(unlisted).toEqual([]);
});

it("takes the menu bar, the Windows tray, the Dock and the update screen from the kit", () => {
  for (const shipped of [
    "resources/trayIcon.png",
    "resources/trayIcon@2x.png",
    "resources/trayIconWin.png",
    "resources/trayIconWin@2x.png",
    "build/icon.png",
    "build/icon.icns",
    "src/renderer/assets/brand/app-icon.png",
  ])
    expect(manifest.files[shipped]?.kit, shipped).toMatch(/^02 App icons\//);
  // The Windows tray is the kit's mark (the crescent a since 2026-11-20), never the retired knot.
  expect(manifest.files["resources/trayIconWin.png"]?.kit).toContain("Windows tray icon");
});

it("no longer carries the old lattice orb with its retired teal", () => {
  expect(existsSync(join(desktop, "src/renderer/components/orb/orb-dots.ts"))).toBe(false);
});
