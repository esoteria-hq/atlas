// Atlas's own page wherever the app is installed: main answers only that page (main/answer.ts), so
// a folder whose name a file address encodes (a space, a %) must not lose it. Chromium keeps the
// address Atlas loads as given, encoded or not, so the check compares the file it names.
import { copyFileSync, mkdirSync, mkdtempSync, realpathSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({ app: { isPackaged: true } }));

const installed = join(realpathSync(mkdtempSync(join(tmpdir(), "atlas-"))), "My 100% Atlas");
mkdirSync(join(installed, "out", "main"), { recursive: true });
symlinkSync(join(__dirname, "../../node_modules"), join(installed, "node_modules"), "junction");
copyFileSync(
  join(__dirname, "../../src/main/app-page.ts"),
  join(installed, "out", "main", "app-page.ts"),
);
const PAGE = join(installed, "out", "renderer", "index.html");
const { isAtlasPage, loadAtlasPage } = (await import(
  pathToFileURL(join(installed, "out", "main", "app-page.ts")).href
)) as typeof import("../../src/main/app-page");

/** The address a window shows once Atlas loads its page into it. */
async function loaded(hash?: string): Promise<string> {
  let shown = "";
  const window = {
    loadURL: async (url: string) => {
      shown = url;
    },
    loadFile: async (path: string, options?: { hash?: string }) => {
      // Electron's loadFile leaves a % in the path as it is, an address no decoder takes back.
      const page = pathToFileURL(path);
      if (options?.hash) page.hash = options.hash;
      shown = page.href.replaceAll("%25", "%");
    },
  };
  await loadAtlasPage(window as never, hash);
  return shown;
}

beforeEach(() => {
  vi.stubEnv("ELECTRON_RENDERER_URL", "");
});

describe("Atlas's page in a folder whose name has a % and a space", () => {
  it("is Atlas's page as the main window shows it", async () => {
    expect(isAtlasPage(await loaded())).toBe(true);
  });

  it("is Atlas's page as the capsule shows it, at its hash", async () => {
    expect(isAtlasPage(await loaded("capsule"))).toBe(true);
  });

  it("is Atlas's page however its address encodes the same file", () => {
    const other = pathToFileURL(PAGE).href.replace("My%20", "%4Dy%20");
    expect(isAtlasPage(other)).toBe(true);
  });

  it("is no other file beside it, nor a page from the web", () => {
    expect(isAtlasPage(pathToFileURL(join(installed, "out", "renderer", "other.html")).href)).toBe(
      false,
    );
    expect(isAtlasPage("https://attacker.example/out/renderer/index.html")).toBe(false);
    expect(isAtlasPage("not a url")).toBe(false);
  });
});
