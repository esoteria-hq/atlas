// The capsule lab never reaches a real microphone: the capsule mounts once its tone replaces
// getUserMedia.
import { act } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { gainFor, installLab, mountCapsule, standInInstalled } from "../lab/lab-stand-ins";

function browsersOwn(): ReturnType<typeof vi.fn> {
  const own = vi.fn(async () => {
    throw new Error("a real microphone was asked for");
  });
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia: own, enumerateDevices: async () => [] },
  });
  return own;
}

afterEach(() => {
  document.body.replaceChildren();
});

describe("the capsule lab", () => {
  it("refuses to mount the capsule over the browser's own getUserMedia", () => {
    const own = browsersOwn();
    const root = document.body.appendChild(document.createElement("div"));
    expect(standInInstalled(window)).toBe(false);
    expect(() => mountCapsule(window, root)).toThrow(/its own getUserMedia/);
    expect(root.querySelector(".capsule")).toBeNull();
    expect(own).not.toHaveBeenCalled();
  });

  it("mounts the real capsule once its tone stands in, and records what it sends", () => {
    const own = browsersOwn();
    const { lab } = installLab(window);
    expect(standInInstalled(window)).toBe(true);
    expect(navigator.mediaDevices.getUserMedia).not.toBe(own);
    const root = document.body.appendChild(document.createElement("div"));
    act(() => void mountCapsule(window, root));
    expect(root.querySelector(".capsule")).not.toBeNull();
    act(() => lab.show({ kind: "notice", text: "Didn't catch that." }));
    expect(root.textContent).toContain("Didn't catch that.");
    expect(lab.all().some((sent) => "kind" in sent && sent.kind === "ready")).toBe(true);
    expect(lab.actions()).toEqual([]);
    expect(own).not.toHaveBeenCalled();
  });

  it("sets the tone so the wave reads the level asked for", () => {
    expect(((gainFor(0.6) / Math.SQRT2) * 4).toFixed(3)).toBe("0.600");
    expect(gainFor(2)).toBe(gainFor(1));
  });
});
