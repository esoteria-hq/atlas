// What Sign out forgets on this computer, asked twice at once (Settings › Account's Sign out, and
// the sign-out heard on the connection): it ends as asked once.
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import { forgetOnSignOut } from "../../src/renderer/store/sign-out";
import { eventually } from "./eventually";

const atlas = window.atlas as AtlasBridge | undefined;

afterEach(() => {
  window.atlas = atlas as AtlasBridge;
  localStorage.clear();
});

describe("forgetting on sign out", () => {
  it("asked twice at once, empties the storage once and keeps this computer's settings", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    localStorage.setItem("atlas.sessions.seen", '{"since":1,"at":{"s-1":2}}');
    let wiped = () => {};
    const forget = vi.fn(
      () =>
        new Promise<void>((done) => {
          wiped = () => {
            localStorage.clear();
            done();
          };
        }),
    );
    window.atlas = { ...atlas, signIn: { ...atlas?.signIn, forget } } as AtlasBridge;

    const first = forgetOnSignOut();
    const second = forgetOnSignOut();
    await eventually(() => expect(forget).toHaveBeenCalled());
    wiped();
    await Promise.all([first, second]);

    expect(forget).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem("atlas.rail.folded")).toBe("1");
    expect(localStorage.getItem("atlas.sessions.seen")).toBeNull();
  });

  it("asked again once done, ends the same", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    const forget = vi.fn(async () => localStorage.clear());
    window.atlas = { ...atlas, signIn: { ...atlas?.signIn, forget } } as AtlasBridge;

    await forgetOnSignOut();
    await forgetOnSignOut();

    expect(forget).toHaveBeenCalledTimes(2);
    expect(localStorage.getItem("atlas.rail.folded")).toBe("1");
  });
});
