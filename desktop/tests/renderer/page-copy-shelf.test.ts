// The page copy's shelf in the app: emptied, it leaves nothing on this computer's disk. IndexedDB
// keeps a cleared record's words in its files until it next compacts, so main deletes the files.
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import { indexedDbShelf } from "../../src/renderer/api/page-copy-shelf";

describe("the page copy's shelf", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("has main delete IndexedDB's files when it is emptied, not only its records", async () => {
    vi.stubGlobal("indexedDB", {});
    const erase = vi.fn(async () => undefined);
    vi.stubGlobal("window", { atlas: { pageCopy: { erase } } satisfies Partial<AtlasBridge> });

    await indexedDbShelf()?.clear();

    expect(erase).toHaveBeenCalledOnce();
  });
});
