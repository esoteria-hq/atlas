// Download: a file saved to the user's Downloads under its own name, never over another file.
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { saveToDownloads, showDownload } from "../../src/main/downloads";

const folder = () => mkdtempSync(join(tmpdir(), "atlas-downloads-"));

describe("saving to Downloads", () => {
  it("saves under the file's own name and answers where", async () => {
    const downloads = folder();
    expect(await saveToDownloads(downloads, "pipeline.pdf", new Uint8Array([1, 2]))).toBe(
      join(downloads, "pipeline.pdf"),
    );
    expect([...readFileSync(join(downloads, "pipeline.pdf"))]).toEqual([1, 2]);
  });

  it("numbers the name rather than write over a file already there", async () => {
    const downloads = folder();
    writeFileSync(join(downloads, "pipeline.pdf"), "the rep's own");
    expect(await saveToDownloads(downloads, "pipeline.pdf", new Uint8Array([3]))).toBe(
      join(downloads, "pipeline (1).pdf"),
    );
    expect(readFileSync(join(downloads, "pipeline.pdf"), "utf8")).toBe("the rep's own");
    expect([...readFileSync(join(downloads, "pipeline (1).pdf"))]).toEqual([3]);
  });

  it("keeps a name to itself: no folders, nothing outside Downloads", async () => {
    const downloads = folder();
    await saveToDownloads(downloads, "../../etc/notes.txt", new Uint8Array([4]));
    expect([...readFileSync(join(downloads, "notes.txt"))]).toEqual([4]);
  });

  it("saves a name Windows can't hold under one it can", async () => {
    const downloads = folder();
    expect(await saveToDownloads(downloads, 'Q3: "plan" <v2>|a?b*.pdf', new Uint8Array([6]))).toBe(
      join(downloads, "Q3_ _plan_ _v2__a_b_.pdf"),
    );
    expect([...readFileSync(join(downloads, "Q3_ _plan_ _v2__a_b_.pdf"))]).toEqual([6]);
    await saveToDownloads(downloads, "tab\there.txt", new Uint8Array([8]));
    expect([...readFileSync(join(downloads, "tab_here.txt"))]).toEqual([8]);
  });

  it("drops the trailing dots and spaces Windows strips from a name", async () => {
    const downloads = folder();
    await saveToDownloads(downloads, "notes. . ", new Uint8Array([7]));
    expect([...readFileSync(join(downloads, "notes"))]).toEqual([7]);
  });

  it("prefixes Windows reserved device names so saving never hits CON/NUL/COM1", async () => {
    const downloads = folder();
    expect(await saveToDownloads(downloads, "CON", new Uint8Array([1]))).toBe(
      join(downloads, "_CON"),
    );
    expect(await saveToDownloads(downloads, "nul.txt", new Uint8Array([2]))).toBe(
      join(downloads, "_nul.txt"),
    );
    expect(await saveToDownloads(downloads, "COM1.pdf", new Uint8Array([3]))).toBe(
      join(downloads, "_COM1.pdf"),
    );
    expect(await saveToDownloads(downloads, "console.txt", new Uint8Array([4]))).toBe(
      join(downloads, "console.txt"),
    );
  });

  it("says when it couldn't", async () => {
    expect(await saveToDownloads(join(folder(), "missing"), "a.txt", new Uint8Array([5]))).toBe(
      null,
    );
  });
});

describe("showing a download in its folder", () => {
  it("shows a copy saved to Downloads", async () => {
    const downloads = folder();
    const saved = await saveToDownloads(downloads, "pipeline.pdf", new Uint8Array([1]));
    const show = vi.fn();
    expect(await showDownload(downloads, saved, show)).toBe(true);
    expect(show).toHaveBeenCalledWith(join(downloads, "pipeline.pdf"));
  });

  it("shows nothing outside Downloads, in a folder within it, or no longer there", async () => {
    const downloads = folder();
    const elsewhere = join(folder(), "notes.txt");
    writeFileSync(elsewhere, "x");
    mkdirSync(join(downloads, "inner"));
    writeFileSync(join(downloads, "inner", "deep.txt"), "x");
    const show = vi.fn();
    for (const path of [
      elsewhere,
      join(downloads, "..", "notes.txt"),
      join(downloads, "inner", "deep.txt"),
      join(downloads, "inner"),
      join(downloads, "gone.pdf"),
      42,
    ])
      expect(await showDownload(downloads, path, show)).toBe(false);
    expect(show).not.toHaveBeenCalled();
  });
});
