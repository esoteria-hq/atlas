// Every brand image the app ships is the brand kit's own file or one
// scripts/make_app_icon.py draws, byte for byte. scripts/brand-kit.json names each one, where it
// came from and its sha256.
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { expect, it } from "vitest";

const desktop = resolve(__dirname, "..");
const manifest = JSON.parse(readFileSync(join(desktop, "scripts", "brand-kit.json"), "utf8")) as {
  files: Record<string, { kit: string; sha256: string }>;
  own: Record<string, { made: string; sha256: string }>;
};
const sha = (path: string) => createHash("sha256").update(readFileSync(path)).digest("hex");

it("ships each brand image as its source's file, byte for byte", () => {
  const off = Object.entries({ ...manifest.files, ...manifest.own })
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
