// What a Sign out pressed on this computer forgets: asked twice, it ends as asked once; when
// forgetting what was typed fails, main still empties the storage (which holds it) and the settings
// come back.
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import { forgetOnSignOut, forgetTyped } from "../../src/renderer/store/sign-out";
import { createUnsent } from "../../src/renderer/store/unsent";

const atlas = window.atlas as AtlasBridge | undefined;

afterEach(() => {
  window.atlas = atlas as AtlasBridge;
  localStorage.clear();
  createUnsent();
});

describe("forgetting on sign out", () => {
  it("asked again once done, ends the same", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    const forget = vi.fn(async () => {
      localStorage.clear();
      return [];
    });
    window.atlas = { ...atlas, signIn: { ...atlas?.signIn, forget } } as AtlasBridge;

    await forgetOnSignOut();
    await forgetOnSignOut();

    expect(forget).toHaveBeenCalledTimes(2);
    expect(localStorage.getItem("atlas.rail.folded")).toBe("1");
  });

  it("when forgetting what was typed fails, still has main empty the storage, and puts the settings back", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    localStorage.setItem("atlas.sessions.seen", '{"since":1,"at":{"s-1":2}}');
    createUnsent().clear = async () => {
      throw new Error("IndexedDB is gone");
    };
    const forget = vi.fn(async () => {
      localStorage.clear();
      return [];
    });
    window.atlas = { ...atlas, signIn: { ...atlas?.signIn, forget } } as AtlasBridge;
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    onTestFinished(() => warn.mockRestore());

    await expect(forgetOnSignOut()).resolves.toEqual([]);

    expect(warn).toHaveBeenCalledWith(expect.stringContaining("IndexedDB is gone"));
    expect(forget).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem("atlas.sessions.seen")).toBeNull();
    expect(localStorage.getItem("atlas.rail.folded")).toBe("1");
  });
});

it("also erases personal spellings when the sign-in changes elsewhere or the user switches profiles", async () => {
  const forget = vi.fn(async () => undefined);
  window.atlas = {
    ...atlas,
    platform: "darwin",
    writing: {
      read: async () => null,
      save: async () => null,
      forget,
    },
  } as AtlasBridge;
  await forgetTyped();
  expect(forget).toHaveBeenCalledTimes(1);
});
