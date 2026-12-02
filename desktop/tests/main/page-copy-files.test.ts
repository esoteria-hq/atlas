// The page copy's files: emptying the copy deletes IndexedDB's files for the window's page, since
// IndexedDB keeps a deleted or overwritten record's words on disk until it next compacts.
import { describe, expect, it, vi } from "vitest";
import { erasePageCopy } from "../../src/main/page-copy-files";

const windowAt = (url: string) => {
  const clearStorageData = vi.fn(async () => undefined);
  return { contents: { getURL: () => url, session: { clearStorageData } }, clearStorageData };
};

describe("erasing the page copy's files", () => {
  it("deletes the packaged page's IndexedDB, and nothing else it keeps", async () => {
    const { contents, clearStorageData } = windowAt(
      "file:///Applications/Atlas.app/Contents/Resources/app.asar/out/renderer/index.html",
    );
    await erasePageCopy(contents);
    expect(clearStorageData).toHaveBeenCalledWith({ origin: "file://", storages: ["indexdb"] });
  });

  it("deletes a development page's IndexedDB at its own address", async () => {
    const { contents, clearStorageData } = windowAt("http://localhost:5173/#capsule");
    await erasePageCopy(contents);
    expect(clearStorageData).toHaveBeenCalledWith({
      origin: "http://localhost:5173",
      storages: ["indexdb"],
    });
  });
});
