// Batch download: saves file sets into one unique Downloads subfolder without overwriting.
import { mkdtempSync, readdirSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { sanitizeDownloadName, saveBatchToDownloads } from "../../src/main/downloads";

const folder = () => mkdtempSync(join(tmpdir(), "atlas-downloads-batch-"));
const bytes = (text: string) => new TextEncoder().encode(text);

describe("sanitizeDownloadName", () => {
  it("preserves dotfiles and Windows/macOS extensions while stripping unsafe chars", () => {
    expect(sanitizeDownloadName(".env")).toBe(".env");
    expect(sanitizeDownloadName(".gitignore")).toBe(".gitignore");
    expect(sanitizeDownloadName(".eslintrc.json")).toBe(".eslintrc.json");
    expect(sanitizeDownloadName("report.final.pdf")).toBe("report.final.pdf");
    expect(sanitizeDownloadName("image.png")).toBe("image.png");
    expect(sanitizeDownloadName("report .pdf")).toBe("report.pdf");
    expect(sanitizeDownloadName("report..pdf")).toBe("report.pdf");
    expect(sanitizeDownloadName('bad:name<1>|"a"?*.txt')).toBe("bad_name_1___a___.txt");
  });

  it("neutralizes path traversal, reserved device names, and dot/empty names", () => {
    expect(sanitizeDownloadName("../../evil.txt")).toBe("evil.txt");
    expect(sanitizeDownloadName("..\\..\\secret\\.env")).toBe(".env");
    expect(sanitizeDownloadName("CON.txt")).toBe("_CON.txt");
    expect(sanitizeDownloadName("nul.tar.gz")).toBe("_nul.tar.gz");
    expect(sanitizeDownloadName("LPT9")).toBe("_LPT9");
    expect(sanitizeDownloadName(".")).toBe("file");
    expect(sanitizeDownloadName("..")).toBe("file");
    expect(sanitizeDownloadName("   ")).toBe("file");
    expect(sanitizeDownloadName("", "Atlas Library")).toBe("Atlas Library");
  });
});

describe("saveBatchToDownloads", () => {
  it("saves into a unique folder and numbers repeated batches without overwriting", async () => {
    const downloads = folder();
    const first = await saveBatchToDownloads(downloads, "Atlas Library", [
      { name: "summary.md", bytes: bytes("first") },
    ]);
    const second = await saveBatchToDownloads(downloads, "Atlas Library", [
      { name: "summary.md", bytes: bytes("second") },
    ]);

    expect(first).toEqual({ folder: join(downloads, "Atlas Library"), saved: 1 });
    expect(second).toEqual({ folder: join(downloads, "Atlas Library (1)"), saved: 1 });
    expect(readFileSync(join(downloads, "Atlas Library", "summary.md"), "utf8")).toBe("first");
    expect(readFileSync(join(downloads, "Atlas Library (1)", "summary.md"), "utf8")).toBe("second");
  });

  it("preserves dotfiles and Windows/macOS extensions inside the batch folder", async () => {
    const downloads = folder();
    const result = await saveBatchToDownloads(downloads, "Atlas Library", [
      { name: ".env", bytes: bytes("API_KEY=1") },
      { name: ".gitignore", bytes: bytes("node_modules/\n") },
      { name: ".eslintrc.json", bytes: bytes("{}") },
      { name: "report.final.pdf", bytes: bytes("%PDF") },
      { name: "image.png", bytes: bytes("PNG") },
    ]);

    expect(result).toEqual({ folder: join(downloads, "Atlas Library"), saved: 5 });
    const dir = join(downloads, "Atlas Library");
    expect(readdirSync(dir).sort()).toEqual([
      ".env",
      ".eslintrc.json",
      ".gitignore",
      "image.png",
      "report.final.pdf",
    ]);
    expect(readFileSync(join(dir, ".env"), "utf8")).toBe("API_KEY=1");
    expect(readFileSync(join(dir, ".gitignore"), "utf8")).toBe("node_modules/\n");
    expect(readFileSync(join(dir, "report.final.pdf"), "utf8")).toBe("%PDF");
    expect(readFileSync(join(dir, "image.png"), "utf8")).toBe("PNG");
  });

  it("neutralizes path traversal and Windows reserved device names", async () => {
    const downloads = folder();
    const result = await saveBatchToDownloads(downloads, "../../escape", [
      { name: "../../evil.txt", bytes: bytes("safe") },
      { name: "CON.txt", bytes: bytes("device") },
      { name: "..", bytes: bytes("fallback") },
    ]);

    expect(result).toEqual({ folder: join(downloads, "escape"), saved: 3 });
    const dir = join(downloads, "escape");
    expect(readdirSync(dir).sort()).toEqual(["_CON.txt", "evil.txt", "file"]);
    expect(readFileSync(join(dir, "evil.txt"), "utf8")).toBe("safe");
    expect(readFileSync(join(dir, "_CON.txt"), "utf8")).toBe("device");
    expect(readFileSync(join(dir, "file"), "utf8")).toBe("fallback");
  });

  it("numbers duplicate filenames within a single batch without overwriting", async () => {
    const downloads = folder();
    const result = await saveBatchToDownloads(downloads, "Atlas Library", [
      { name: "photo.png", bytes: bytes("one") },
      { name: "photo.png", bytes: bytes("two") },
      { name: ".env", bytes: bytes("env1") },
      { name: ".env", bytes: bytes("env2") },
    ]);

    expect(result).toEqual({ folder: join(downloads, "Atlas Library"), saved: 4 });
    const dir = join(downloads, "Atlas Library");
    expect(readdirSync(dir).sort()).toEqual([".env", ".env (1)", "photo (1).png", "photo.png"]);
    expect(readFileSync(join(dir, "photo.png"), "utf8")).toBe("one");
    expect(readFileSync(join(dir, "photo (1).png"), "utf8")).toBe("two");
    expect(readFileSync(join(dir, ".env"), "utf8")).toBe("env1");
    expect(readFileSync(join(dir, ".env (1)"), "utf8")).toBe("env2");
  });

  it("returns null for empty batches or missing base folder without creating folders", async () => {
    const downloads = folder();
    expect(await saveBatchToDownloads(downloads, "Atlas Library", [])).toBeNull();
    expect(readdirSync(downloads)).toEqual([]);

    expect(
      await saveBatchToDownloads(join(downloads, "missing"), "Atlas Library", [
        { name: "a.txt", bytes: bytes("a") },
      ]),
    ).toBeNull();
  });

  it("falls back to Atlas Library when folderName sanitizes empty", async () => {
    const downloads = folder();
    const result = await saveBatchToDownloads(downloads, "..", [
      { name: "note.txt", bytes: bytes("hi") },
    ]);
    expect(result).toEqual({ folder: join(downloads, "Atlas Library"), saved: 1 });
  });
});
