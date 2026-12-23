// Pictures Atlas draws in code (src/main/picture-render.ts) and their typefaces.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { answerer } from "../../src/main/device/asks";
import { PICTURE_FACES, withPictureFonts } from "../../src/main/picture-fonts";
import { offscreenPictureRenderer, pictureRenderHandler } from "../../src/main/picture-render";
import { WORDS } from "../../src/main/picture-words";
import { SealedPages } from "../../src/main/sealed-pages";

type Said = (event: { level: string; message: string }) => void;

const page = vi.hoisted(() => ({
  png: new Uint8Array([137, 80, 78, 71]),
  says: [] as { level: string; message: string }[],
  settled: { unfinished: false, cutOff: [] as string[] },
  words: [] as unknown,
  options: null as null | Record<string, unknown>,
  size: { width: 1800, height: 2400 },
  destroyed: 0,
}));
vi.mock("electron", () => ({
  BrowserWindow: class {
    private said: Said = () => {};
    constructor(options: Record<string, unknown>) {
      page.options = options;
    }
    readonly webContents = {
      on: (name: string, listener: Said) => {
        if (name === "console-message") this.said = listener;
      },
      setWindowOpenHandler: () => {},
      loadURL: async () => {
        for (const each of page.says) this.said(each);
      },
      executeJavaScript: async (script: string) => (script === WORDS ? page.words : page.settled),
    };
    destroy = () => {
      page.destroyed += 1;
    };
  },
}));

// How the shot is taken has tests of its own (picture-shot.test.ts).
vi.mock("../../src/main/picture-shot", () => ({
  shotOf: async () => ({
    getSize: () => page.size,
    toPNG: () => Buffer.from(page.png),
    toJPEG: () => Buffer.from("jpeg"),
  }),
}));

const draw = () => offscreenPictureRenderer.draw("atlas-page://1/", { width: 900, height: 1200 });

describe("picture.render", () => {
  it("draws in an offscreen window half the page's size, so no screen cuts it", async () => {
    const before = page.destroyed;
    const drawn = await draw();

    expect(page.options).toMatchObject({
      show: false,
      width: 450,
      height: 600,
      webPreferences: { sandbox: true, zoomFactor: 0.5, offscreen: { deviceScaleFactor: 4 } },
    });
    expect(drawn).toEqual({
      media_type: "image/png",
      data: Buffer.from(page.png).toString("base64"),
      errors: [],
      cut_off: [],
      unfinished: false,
      words: [],
    });
    expect(page.destroyed).toBe(before + 1);
  });

  it("says the words the picture shows, and takes nothing else a page's scripts may answer", async () => {
    page.words = ["Summer party", 7, "", null, "x".repeat(300)];
    expect((await draw()).words).toEqual(["Summer party", "x".repeat(200)]);
    page.words = { forged: true };
    expect((await draw()).words).toEqual([]);
    page.words = [];
  });

  it("tells the page's errors, but not Chromium's line about the sealed policy", async () => {
    page.says = [
      { level: "error", message: "Unrecognized Content-Security-Policy directive 'webrtc'." },
      { level: "warning", message: "slow" },
      { level: "error", message: "Uncaught ReferenceError: nope is not defined" },
    ];
    page.settled = { unfinished: true, cutOff: ["Rua do Alecrim"] };
    const drawn = await draw();
    page.says = [];
    page.settled = { unfinished: false, cutOff: [] };

    expect(drawn.errors).toEqual(["Uncaught ReferenceError: nope is not defined"]);
    expect(drawn.cut_off).toEqual(["Rua do Alecrim"]);
    expect(drawn.unfinished).toBe(true);
  });

  it("sends a JPEG when the PNG is too big for the engine's socket", async () => {
    const small = page.png;
    page.png = new Uint8Array(9 * 1024 * 1024);
    const drawn = await draw();
    page.png = small;

    expect(drawn.media_type).toBe("image/jpeg");
    expect(Buffer.from(drawn.data, "base64").toString()).toBe("jpeg");
  });

  it("refuses a picture that isn't the size asked for", async () => {
    const right = page.size;
    page.size = { width: 1, height: 1 };
    await expect(draw()).rejects.toThrow("it came out 1 by 1 pixels");
    page.size = right;
  });

  it("answers with every app switched off, and refuses in words when drawing fails", async () => {
    const answer = answerer(
      () => [],
      pictureRenderHandler(new SealedPages(), {
        draw: async () => {
          throw new Error("nothing was drawn");
        },
      }),
    );
    await expect(
      answer({
        type: "ask",
        id: "1",
        method: "picture.render",
        params: { html: "<p>hi</p>", width: 1080, height: 1080 },
      }),
    ).rejects.toThrow("Atlas couldn't draw this picture: nothing was drawn");
  });
});

describe("a picture's typefaces", () => {
  const read = (file: string) => `<${file}>`;

  it("puts only the faces the page names in its head, italics too", () => {
    const html = withPictureFonts(
      "<!doctype html><html><head><title>x</title></head>Fraunces",
      read,
    );
    expect(html.startsWith("<!doctype html><html><head><style>@font-face")).toBe(true);
    expect(html).toContain("base64,<fraunces>");
    expect(html).toContain("base64,<fraunces-italic>");
    expect(html).not.toContain("<jost>");
    expect(html).toContain(`document.fonts.load('16px "Fraunces"')`);
  });

  it("leaves a page that names none as it is, and keeps the doctype first without a head", () => {
    expect(withPictureFonts("<p>plain</p>", read)).toBe("<p>plain</p>");
    expect(withPictureFonts("<!doctype html><p>Jost</p>", read)).toMatch(/^<!doctype html><style>/);
  });

  it("ships a file for every face", () => {
    const folder = join(__dirname, "..", "..", "resources", "picture-fonts");
    for (const { file, italic } of Object.values(PICTURE_FACES)) {
      expect(existsSync(join(folder, `${file}.woff2`)), file).toBe(true);
      if (italic) expect(existsSync(join(folder, `${file}-italic.woff2`)), file).toBe(true);
    }
  });
});
