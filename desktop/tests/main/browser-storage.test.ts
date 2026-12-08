// The window's browser storage, emptied at sign-out (main/browser-storage.ts).
import { describe, expect, it, vi } from "vitest";
import { emptyBrowserStorage } from "../../src/main/browser-storage";

const session = (words: string[]) => {
  const said: unknown[][] = [];
  return {
    said,
    clearStorageData: vi.fn(async (...args: unknown[]) => void said.push(["storage", ...args])),
    clearCache: vi.fn(async () => void said.push(["cache"])),
    clearAuthCache: vi.fn(async () => void said.push(["sign-ins"])),
    listWordsInSpellCheckerDictionary: vi.fn(async () => [...words]),
    removeWordFromSpellCheckerDictionary: vi.fn((word: string) => {
      said.push(["word", word]);
      return true;
    }),
  };
};

describe("emptying the window's browser storage", () => {
  it("clears every storage of every page, the cache, sign-ins and the words the user taught", async () => {
    const here = session(["Priya", "Northwind"]);

    await emptyBrowserStorage(here);

    expect(here.said).toEqual([
      ["storage"],
      ["cache"],
      ["sign-ins"],
      ["word", "Priya"],
      ["word", "Northwind"],
    ]);
  });
});
