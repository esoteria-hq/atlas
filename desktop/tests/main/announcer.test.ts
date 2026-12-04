// On Windows Narrator speaks only what the focused window raises, and the helper has no
// announcement: an announcement goes to the main window's live region there, the helper on a Mac.
import { describe, expect, it } from "vitest";
import { announcer } from "../../src/main/announcer";

function heard(platform: NodeJS.Platform) {
  const helper: string[] = [];
  const mainWindow: string[] = [];
  const announce = announcer(platform, {
    helper: (words) => void helper.push(words),
    mainWindow: (words) => void mainWindow.push(words),
  });
  announce("Listening");
  announce("Finish setting up Atlas. Open Atlas.");
  return { helper, mainWindow };
}

describe("an announcement", () => {
  it("goes to the main window on Windows, never to the helper", () => {
    expect(heard("win32")).toEqual({
      helper: [],
      mainWindow: ["Listening", "Finish setting up Atlas. Open Atlas."],
    });
  });

  it("goes to the helper on a Mac, as VoiceOver says it whatever has focus", () => {
    expect(heard("darwin")).toEqual({
      helper: ["Listening", "Finish setting up Atlas. Open Atlas."],
      mainWindow: [],
    });
  });
});
