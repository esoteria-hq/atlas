// Apps known to open on ⌥Space too, found among the running processes.
import { describe, expect, it } from "vitest";
import { alsoOnKey } from "../../src/main/key-neighbours";

const ps = [
  "/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder",
  "/Applications/ChatGPT.app/Contents/MacOS/ChatGPT",
].join("\n");

describe("an app that also opens on Talk to Atlas's key", () => {
  it("is named while it runs and the key is ⌥Space", () => {
    expect(alsoOnKey("Alt+Space", ps)).toBe("ChatGPT");
    expect(alsoOnKey("Alt+Space", "/Applications/Alfred 5.app/Contents/MacOS/Alfred")).toBe(
      "Alfred",
    );
  });

  it("isn't named for another key, or when none runs", () => {
    expect(alsoOnKey("Control+Alt+J", ps)).toBeNull();
    expect(alsoOnKey("Alt+Space", "/Applications/Notes.app/Contents/MacOS/Notes")).toBeNull();
  });
});
