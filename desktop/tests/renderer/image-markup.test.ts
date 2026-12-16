import { afterEach, describe, expect, it, vi } from "vitest";
import {
  MARKUP_COLORS,
  type MarkupItem,
  appendMarkupPrompt,
  compositeMarkupPng,
  drawMarkupOnContext,
  formatMarkupPrompt,
  markedFileName,
  pinInkColor,
  pinRingColor,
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

describe("MARKUP_COLORS and pin contrast helpers", () => {
  it("exposes all five brand palette colors with contrasting pin ink and ring colors", () => {
    expect(MARKUP_COLORS.map((entry) => entry.value)).toEqual([
      "#e23d28",
      "#ff8a3d",
      "#68c4ff",
      "#121117",
      "#ffffff",
    ]);
    expect(pinInkColor("#ffffff")).toBe("#121117");
    expect(pinInkColor("#68c4ff")).toBe("#121117");
    expect(pinInkColor("#e23d28")).toBe("#ffffff");
    expect(pinRingColor("#ffffff")).toBe("#121117");
    expect(pinRingColor("#121117")).toBe("#ffffff");
  });
});

describe("drawMarkupOnContext", () => {
  it("renders strokes, arrowheads, and numbered circular pins onto a 2D context", () => {
    const calls: string[] = [];
    const filledTexts: string[] = [];
    const ctx = {
      save: vi.fn(() => calls.push("save")),
      restore: vi.fn(() => calls.push("restore")),
      beginPath: vi.fn(() => calls.push("beginPath")),
      moveTo: vi.fn(() => calls.push("moveTo")),
      lineTo: vi.fn(() => calls.push("lineTo")),
      closePath: vi.fn(() => calls.push("closePath")),
      stroke: vi.fn(() => calls.push("stroke")),
      fill: vi.fn(() => calls.push("fill")),
      arc: vi.fn(() => calls.push("arc")),
      fillText: vi.fn((text: string) => filledTexts.push(text)),
      strokeStyle: "",
      fillStyle: "",
      lineWidth: 0,
      lineCap: "butt",
      lineJoin: "miter",
      font: "",
      textAlign: "start",
      textBaseline: "alphabetic",
    } as unknown as CanvasRenderingContext2D;

    const items: MarkupItem[] = [
      {
        kind: "stroke",
        id: "s1",
        color: "#e23d28",
        points: [
          { x: 0.1, y: 0.2 },
          { x: 0.3, y: 0.4 },
        ],
      },
      {
        kind: "arrow",
        id: "a1",
        color: "#ff8a3d",
        start: { x: 0.2, y: 0.2 },
        end: { x: 0.7, y: 0.5 },
      },
      {
        kind: "pin",
        id: "p1",
        color: "#121117",
        at: { x: 0.5, y: 0.5 },
        note: "First",
      },
      {
        kind: "pin",
        id: "p2",
        color: "#ffffff",
        at: { x: 0.8, y: 0.2 },
        note: "Second",
      },
    ];

    drawMarkupOnContext(ctx, 1000, 800, items);

    expect(ctx.moveTo).toHaveBeenCalled();
    expect(ctx.lineTo).toHaveBeenCalled();
    expect(ctx.stroke).toHaveBeenCalled();
    expect(ctx.arc).toHaveBeenCalledTimes(2);
    expect(filledTexts).toEqual(["1", "2"]);
  });
});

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

  it("composites the decoded image and markup onto a canvas PNG when 2D context is available", async () => {
    const close = vi.fn();
    const bitmap = { width: 400, height: 300, close };
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn(async () => bitmap),
    );
    const drawImage = vi.fn();
    const fakeCtx = {
      drawImage,
      save: vi.fn(),
      restore: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      closePath: vi.fn(),
      stroke: vi.fn(),
      fill: vi.fn(),
      arc: vi.fn(),
      fillText: vi.fn(),
    } as unknown as CanvasRenderingContext2D;

    vi.stubGlobal("document", {
      createElement: (tagName: string) => {
        if (tagName === "canvas") {
          return {
            width: 0,
            height: 0,
            getContext: () => fakeCtx,
            toBlob: (cb: (blob: Blob | null) => void) =>
              cb(new Blob([new Uint8Array([1, 2, 3, 4])], { type: "image/png" })),
          } as unknown as HTMLCanvasElement;
        }
        throw new Error(`unexpected tag ${tagName}`);
      },
    });

    const file = await compositeMarkupPng(new Uint8Array([9, 9]), "image/png", "hero.png", [
      { kind: "pin", id: "p1", color: "#e23d28", at: { x: 0.25, y: 0.5 }, note: "Center this" },
    ]);

    expect(drawImage).toHaveBeenCalledWith(bitmap, 0, 0, 400, 300);
    expect(fakeCtx.fillText).toHaveBeenCalledWith("1", expect.any(Number), expect.any(Number));
    expect(close).toHaveBeenCalled();
    expect(file.name).toBe("hero-marked.png");
    expect(new Uint8Array(await file.arrayBuffer())).toEqual(new Uint8Array([1, 2, 3, 4]));
  });
});
