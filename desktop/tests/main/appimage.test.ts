// Atlas updates itself on Linux only when it runs from its own AppImage: APPIMAGE alone can be left
// over from another AppImage that started it (a terminal or editor running as one).
import { describe, expect, it } from "vitest";
import { ownAppImage } from "../../src/main/appimage";

const MOUNT = "/tmp/.mount_AtlasXy12";

describe("whether Atlas runs from its own AppImage", () => {
  it("is its own when the AppImage runtime mounted the folder Atlas runs from", () => {
    const env = { APPIMAGE: "/home/me/Atlas.AppImage", APPDIR: MOUNT };
    expect(ownAppImage(env, `${MOUNT}/Atlas`)).toBe("/home/me/Atlas.AppImage");
  });

  it.each([
    ["no AppImage at all", {}, "/opt/Atlas/Atlas"],
    [
      "another AppImage's, left in the environment",
      { APPIMAGE: "/home/me/Editor.AppImage", APPDIR: "/tmp/.mount_Editor9" },
      "/opt/Atlas/Atlas",
    ],
    ["an AppImage named with no mount", { APPIMAGE: "/home/me/Atlas.AppImage" }, `${MOUNT}/Atlas`],
    [
      "a mount that only starts with the same letters",
      { APPIMAGE: "/home/me/Atlas.AppImage", APPDIR: MOUNT },
      `${MOUNT}9/Atlas`,
    ],
  ])("is not, with %s", (_, env, execPath) => {
    expect(ownAppImage(env, execPath)).toBeNull();
  });
});
