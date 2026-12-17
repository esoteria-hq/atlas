// window.atlas.pages and .canvases: pages and Canvases Atlas made, served sealed for a frame. Main
// answers in main/sealed-pages.ts and main/canvas-pdf.ts.
import type { ShownCanvas } from "../bridge";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Web pages Atlas made, served sealed for the side pane's frame (no network, no window.atlas). */
    pages: {
      /** Keeps the page and gives the atlas-page: address its frame loads. */
      serve(html: string): Promise<string>;
      /** The same for an MCP App card's page, its policy opened to just the https origins the app
       * declared it reaches (`connect`) and loads from (`resource`). On Web, `cardId` and an
       * optional signed view `token` address `/mcp-apps/<cardId>`. */
      serveApp(
        html: string,
        origins: { connect: string[]; resource: string[]; cardId?: string; token?: string },
      ): Promise<string>;
    };
    /** Canvases, drawn by the kit in a sealed frame like a web page (main/canvas-frames.ts). */
    canvases: {
      /** The address of a sealed page drawing `canvas`: an atlas-page: one in the app, the
       * engine's `/canvases/<file id>` on the website. */
      serve(canvas: ShownCanvas): Promise<string>;
      /** Saves the Canvas as a PDF in Downloads, named for its `title`: the path of the copy, or
       * null when it couldn't. The website has none: a browser can't print a sealed frame. */
      savePdf?(canvas: ShownCanvas & { title: string }): Promise<string | null>;
    };
  }
}

export const pagesEdge = edge("pages", {
  serve: invoke("atlas:page-serve", 1),
  serveApp: invoke("atlas:app-page-serve", 2),
});

export const canvasesEdge = edge("canvases", {
  serve: invoke("atlas:canvas-serve", 1),
  savePdf: invoke("atlas:canvas-save-pdf", 1),
});
