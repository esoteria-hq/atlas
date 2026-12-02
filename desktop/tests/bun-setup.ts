// What every test file finds before it loads under `bun test`, as vitest.config.ts gave it: UTC's
// clock, Electron's binary path, and Electron's named exports as vitest's Node
// interop gave them to a file that doesn't mock it (each undefined: in Node the package is only a
// path, and no test launches it).
import { mock } from "bun:test";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const DESKTOP = fileURLToPath(new URL("..", import.meta.url));
process.env.TZ = "UTC";
process.env.ELECTRON_OVERRIDE_DIST_PATH = join(DESKTOP, "node_modules/electron/dist");

/** Every name any desktop file imports from "electron", read from the sources. */
function electronNames(): string[] {
  const names = new Set<string>();
  const walk = (dir: string): void => {
    for (const entry of readdirSync(join(DESKTOP, dir), { withFileTypes: true })) {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) walk(path);
      else if (/\.tsx?$/.test(entry.name))
        for (const found of readFileSync(join(DESKTOP, path), "utf8").matchAll(
          /import\s*\{([^}]*)\}\s*from\s*"electron"/g,
        ))
          for (const part of (found[1] ?? "").split(","))
            names.add(
              part
                .replace(/^\s*type\s+/, "")
                .split(" as ")[0]
                ?.trim() ?? "",
            );
    }
  };
  walk("src");
  walk("tests");
  names.delete("");
  return [...names];
}

// The package's own answer in Node, the binary's path, read as its index.js reads it (path.txt),
// without loading it: a module loaded before its mock keeps the exports it had.
const dist = join(DESKTOP, "node_modules/electron");
const named = join(dist, "path.txt");
const binary = join(dist, "dist", existsSync(named) ? readFileSync(named, "utf8") : "electron");
void mock.module("electron", () => ({
  default: binary,
  ...Object.fromEntries(electronNames().map((name) => [name, undefined])),
}));
