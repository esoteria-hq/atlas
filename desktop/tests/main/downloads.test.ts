// Download: a file saved to the user's Downloads under its own name, never over another file.
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { saveToDownloads } from "../../src/main/downloads";

const folder = () => mkdtempSync(join(tmpdir(), "atlas-downloads-"));

describe("saving to Downloads", () => {
  it("saves under the file's own name", async () => {
    const downloads = folder();
    expect(await saveToDownloads(downloads, "pipeline.pdf", new Uint8Array([1, 2]))).toBe(true);
    expect([...readFileSync(join(downloads, "pipeline.pdf"))]).toEqual([1, 2]);
  });

  it("numbers the name rather than write over a file already there", async () => {
    const downloads = folder();
    writeFileSync(join(downloads, "pipeline.pdf"), "the rep's own");
    await saveToDownloads(downloads, "pipeline.pdf", new Uint8Array([3]));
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
      true,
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

  it("says when it couldn't", async () => {
    expect(await saveToDownloads(join(folder(), "missing"), "a.txt", new Uint8Array([5]))).toBe(
      false,
    );
  });
});
