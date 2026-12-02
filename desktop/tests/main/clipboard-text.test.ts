// The Mac clipboard's text, read for the main window alone as the user pastes into their cloud
// computer's Screen in Take over.
import { describe, expect, it, vi } from "vitest";
import { clipboardTextFor, writeClipboardTextFor } from "../../src/main/clipboard-text";

const mainContents = {};
const mainWindow = (focused: boolean) => ({ webContents: mainContents, isFocused: () => focused });
const clipboard = () => Promise.resolve("pa55word");

describe("the clipboard's text for the Screen's paste", () => {
  it("is the main window's to read while it is in front", async () => {
    expect(await clipboardTextFor(mainContents, mainWindow(true), clipboard)).toBe("pa55word");
  });

  it("is never given to another window, such as the capsule", async () => {
    expect(await clipboardTextFor({}, mainWindow(true), clipboard)).toBe("");
  });

  it("is never read while the main window is in the background", async () => {
    expect(await clipboardTextFor(mainContents, mainWindow(false), clipboard)).toBe("");
  });
});

describe("copying text through the main window's clipboard bridge", () => {
  it("copies the exact text only for the focused main window", async () => {
    const write = vi.fn(async () => undefined);
    expect(
      await writeClipboardTextFor(mainContents, mainWindow(true), "fixture token", write),
    ).toBe(true);
    expect(write).toHaveBeenCalledWith("fixture token");
  });

  it.each([
    ["another window", {}, true, "fixture token"],
    ["an unfocused main window", mainContents, false, "fixture token"],
    ["a non-text payload", mainContents, true, { text: "fixture token" }],
    ["oversized text", mainContents, true, "x".repeat(16_385)],
  ])("refuses %s without touching the clipboard", async (_name, sender, focused, text) => {
    const write = vi.fn(async () => undefined);
    expect(await writeClipboardTextFor(sender, mainWindow(focused), text, write)).toBe(false);
    expect(write).not.toHaveBeenCalled();
  });

  it("does not claim a clipboard write succeeded when the operating system refuses", async () => {
    await expect(
      writeClipboardTextFor(mainContents, mainWindow(true), "fixture token", async () => {
        throw new Error("Clipboard unavailable");
      }),
    ).rejects.toThrow("Clipboard unavailable");
  });
});
