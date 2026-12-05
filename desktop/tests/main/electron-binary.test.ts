// Loading the electron package in a test gives the path vitest.config.ts sets and never downloads
// the binary.
// In Node the package's entry downloads a missing binary, and GitHub's download sometimes answers
// 504.
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, it } from "vitest";

const PACKAGE_ENTRY = fileURLToPath(
  new URL("../../node_modules/electron/index.js", import.meta.url),
);
const BINARY_DIR = fileURLToPath(new URL("../../node_modules/electron/dist", import.meta.url));

it("gives the binary's path without downloading it, where no binary was ever installed", () => {
  const bare = mkdtempSync(join(tmpdir(), "electron-package-"));
  try {
    copyFileSync(PACKAGE_ENTRY, join(bare, "index.js"));
    const loaded = execFileSync(
      process.execPath,
      ["-e", `process.stdout.write(require(${JSON.stringify(join(bare, "index.js"))}))`],
      { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] },
    );

    expect(loaded).toBe(join(BINARY_DIR, "electron"));
  } finally {
    rmSync(bare, { recursive: true, force: true });
  }
});
