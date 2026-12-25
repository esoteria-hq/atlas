import { afterEach, describe, expect, it, vi } from "vitest";
import {
  type MarkupItem,
  appendMarkupPrompt,
  compositeMarkupPng,
  formatMarkupPrompt,
  markedFileName,
} from "../../src/renderer/lib/image-markup";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("markedFileName", () => {
  it("appends -marked.png to an image stem without doubling -marked", () => {
    expect(markedFileName("landing.png")).toBe("landing-marked.png");
    expect(markedFileName("hero.v2.jpg")).toBe("hero.v2-marked.png");
    expect(markedFileName("landing-marked.png")).toBe("landing-marked.png");
    expect(markedFileName("screenshot")).toBe("screenshot-marked.png");
    expect(markedFileName("   ")).toBe("image-marked.png");
  });
});

describe("formatMarkupPrompt", () => {
  it("returns empty string when there are no pins", () => {
    const drawingsOnly: MarkupItem[] = [
      {
        kind: "stroke",
        id: "s1",
        color: "#e23d28",
        points: [
          { x: 0.1, y: 0.2 },
          { x: 0.4, y: 0.5 },
        ],
      },
      {
        kind: "arrow",
        id: "a1",
        color: "#68c4ff",
        start: { x: 0.2, y: 0.3 },
        end: { x: 0.6, y: 0.7 },
      },
    ];
    expect(formatMarkupPrompt("shot.png", [])).toBe("");
    expect(formatMarkupPrompt("shot.png", drawingsOnly)).toBe("");
  });

  it("formats numbered pin coordinates and notes in order", () => {
    const items: MarkupItem[] = [
      {
        kind: "stroke",
        id: "s1",
        color: "#e23d28",
        points: [
          { x: 0.1, y: 0.1 },
          { x: 0.2, y: 0.2 },
        ],
      },
      {
        kind: "pin",
        id: "p1",
        color: "#e23d28",
        at: { x: 0.244, y: 0.541 },
        note: "Make this button higher contrast",
      },
      {
        kind: "pin",
        id: "p2",
        color: "#68c4ff",
        at: { x: 0.8, y: 0.15 },
        note: "   ",
      },
    ];
    expect(formatMarkupPrompt("landing-marked.png", items)).toBe(
      "Marked up landing-marked.png:\n" +
        "Pin 1 (24%, 54%): Make this button higher contrast\n" +
        "Pin 2 (80%, 15%)",
    );
  });
});

describe("appendMarkupPrompt", () => {
  it("preserves existing draft text and skips empty prompts", () => {
    expect(appendMarkupPrompt("Existing draft", "")).toBe("Existing draft");
    expect(appendMarkupPrompt("", "Marked up a.png:\nPin 1 (10%, 20%): Fix")).toBe(
      "Marked up a.png:\nPin 1 (10%, 20%): Fix",
    );
    expect(
      appendMarkupPrompt("Update this screen  ", "Marked up a.png:\nPin 1 (10%, 20%): Fix"),
    ).toBe("Update this screen\n\nMarked up a.png:\nPin 1 (10%, 20%): Fix");
  });
});

describe("MARKUP_COLORS and pin contrast helpers", () => {});

describe("drawMarkupOnContext", () => {});

describe("compositeMarkupPng", () => {
  it("falls back cleanly to a marked PNG File when canvas 2D is unavailable", async () => {
    const source = new Uint8Array([137, 80, 78, 71]);
    const file = await compositeMarkupPng(source, "image/png", "mockup.jpg", [
      { kind: "pin", id: "p1", color: "#e23d28", at: { x: 0.5, y: 0.5 }, note: "Swap icon" },
    ]);
    expect(file).toBeInstanceOf(File);
    expect(file.name).toBe("mockup-marked.png");
    expect(file.type).toBe("image/png");
    expect(new Uint8Array(await file.arrayBuffer())).toEqual(source);
  });
});
