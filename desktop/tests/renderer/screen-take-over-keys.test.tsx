// Taken over, the Screen passes every key to the cloud computer, held ones too, on a Mac and on
// Windows alike: the fresh-press guard lets keys inside the Screen's view pass (screen-view.ts marks
// it `data-keys-pass`), so a held Return or Space reaches noVNC as the user holds it.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import { guardKeys } from "../../src/renderer/components/fresh-press-guard";

const novnc = vi.hoisted(() => ({ heard: [] as string[] }));
vi.mock("@novnc/novnc", () => ({
  default: class {
    viewOnly = true;
    constructor(target: HTMLElement) {
      const canvas = document.createElement("canvas");
      canvas.tabIndex = 0;
      target.append(canvas);
      canvas.addEventListener("keydown", (event) =>
        novnc.heard.push(`${event.key}${event.repeat ? "*" : ""}`),
      );
    }
    sendKey() {}
    disconnect() {}
    addEventListener() {}
  },
}));
// dom-setup.ts stands in for the Screen's view in every renderer test; this one runs the real one.
vi.unmock("../../src/renderer/app/screen/screen-view");
const { openScreenView } = await vi.importActual<
  typeof import("../../src/renderer/app/screen/screen-view")
>("../../src/renderer/app/screen/screen-view");

const keyDown = (element: Element, init: KeyboardEventInit) =>
  element.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, ...init }));

describe("the Screen taken over, with the fresh-press guard on the window", () => {
  let off: () => void;
  beforeEach(() => {
    off = guardKeys(window);
    novnc.heard.length = 0;
  });
  afterEach(() => {
    off();
    document.body.innerHTML = "";
  });

  for (const platform of ["darwin", "win32"] as const)
    it(`passes a held Return and a held Space to the cloud computer on ${platform}`, () => {
      window.atlas = {
        platform,
        clipboard: { readText: () => Promise.resolve("") },
      } as Partial<AtlasBridge> as AtlasBridge;
      const target = document.createElement("div");
      document.body.append(target);
      const view = openScreenView(target, "ws://screen", []);
      view.setViewOnly(false);
      const canvas = target.querySelector("canvas") as HTMLCanvasElement;
      for (const key of ["Enter", " "]) {
        keyDown(canvas, { key });
        for (let i = 0; i < 5; i++) keyDown(canvas, { key, repeat: true });
      }
      expect(novnc.heard).toEqual([
        "Enter",
        ...Array<string>(5).fill("Enter*"),
        " ",
        ...Array<string>(5).fill(" *"),
      ]);
      view.disconnect();
      expect("keysPass" in target.dataset).toBe(false);
    });

  // F9 (SAFETY-READ-B1): keys pass the guard only while taken over, never in view-only.
  it("lets keys pass only from take-over, and stops at view-only again", () => {
    window.atlas = {
      platform: "darwin",
      clipboard: { readText: () => Promise.resolve("") },
    } as Partial<AtlasBridge> as AtlasBridge;
    const target = document.createElement("div");
    document.body.append(target);
    const view = openScreenView(target, "ws://screen", []);
    expect("keysPass" in target.dataset).toBe(false);
    view.setViewOnly(false);
    expect("keysPass" in target.dataset).toBe(true);
    view.setViewOnly(true);
    expect("keysPass" in target.dataset).toBe(false);
    view.disconnect();
  });
});
