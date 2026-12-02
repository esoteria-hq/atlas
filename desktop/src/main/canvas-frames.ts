// A Canvas's page for the side pane's sealed frame (.scratch/files-and-documents/issues/16): the
// kit's runtime (out/canvas/runtime.js, `bun run canvas:build`) and the Canvas's compiled module,
// both inline, served on its own atlas-page: address by `SealedPages`, whose policy loads nothing
// from anywhere, so the Canvas reaches no network, and whose frame's sandbox keeps it from
// Atlas's window and `window.atlas`.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { ShownCanvas } from "../preload/bridge";
import { type CanvasTheme, isCanvasTheme } from "../shared/canvas-theme";
import { isRecord } from "../shared/narrow";

/** Text inline in a script element, which ends at the first `</script` it holds. */
const inScript = (code: string): string =>
  code.replace(/<\/(script)/gi, "<\\/$1").replace(/<!--/g, "<\\!--");

/** The page that draws `module` (CommonJS, as the engine's compiler writes it) in `theme`, with
 * its live sources' values and its pictures as `carried` gives them (a PDF's; the side pane sends
 * them in messages instead). */
export function canvasPage(
  runtime: string,
  module: string,
  theme: CanvasTheme,
  carried: Pick<ShownCanvas, "sources" | "pictures"> = {},
): string {
  const options = { theme, sources: carried.sources ?? {}, pictures: carried.pictures ?? {} };
  return [
    "<!doctype html>",
    `<html lang="en" data-theme="${theme}"><head><meta charset="utf-8">`,
    '<meta name="viewport" content="width=device-width, initial-scale=1"></head>',
    '<body><div id="canvas"></div>',
    `<script>${inScript(runtime)}</script>`,
    "<script>window.AtlasCanvas.mount(function (require, exports) {\n",
    inScript(module),
    `\n}, ${inScript(JSON.stringify(options))});</script>`,
    "</body></html>",
  ].join("");
}

let runtime: string | undefined;

/** The kit's runtime as the build wrote it beside main. */
export function canvasRuntime(folder: string = join(__dirname, "..", "canvas")): string {
  runtime ??= readFileSync(join(folder, "runtime.js"), "utf8");
  return runtime;
}

/** What the renderer asks to draw, as `window.atlas.canvases` takes it. */
export const isShownCanvas = (value: unknown): value is ShownCanvas =>
  isRecord(value) &&
  typeof value["fileId"] === "string" &&
  typeof value["module"] === "string" &&
  isCanvasTheme(value["theme"]) &&
  (value["sources"] === undefined || isRecord(value["sources"])) &&
  (value["pictures"] === undefined || isRecord(value["pictures"]));
