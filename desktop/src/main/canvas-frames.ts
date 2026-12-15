// A Canvas's page for the side pane's sealed frame: the kit's runtime and the Canvas's module
// inline,
// served by `SealedPages`, whose policy loads nothing, so the Canvas reaches no network.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { ShownCanvas } from "../preload/bridge";
import { type CanvasTheme, isCanvasTheme } from "../shared/canvas-theme";
import { isRecord } from "../shared/narrow";

// A script element ends at the first `</script` it holds.
const inScript = (code: string): string =>
  code.replace(/<\/(script)/gi, "<\\/$1").replace(/<!--/g, "<\\!--");

/** The page that draws `module` (CommonJS, as the engine's compiler writes it) in `theme`. */
export function canvasPage(
  runtime: string,
  module: string,
  theme: CanvasTheme,
  carried: Pick<ShownCanvas, "sources" | "pictures"> & {
    shared?: boolean;
    initialScrollY?: number;
  } = {},
): string {
  const options = {
    theme,
    sources: carried.sources ?? {},
    pictures: carried.pictures ?? {},
    ...(carried.shared !== undefined && { shared: carried.shared }),
    ...(carried.initialScrollY !== undefined && { initialScrollY: carried.initialScrollY }),
  };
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

export function canvasRuntime(folder: string = join(__dirname, "..", "canvas")): string {
  runtime ??= readFileSync(join(folder, "runtime.js"), "utf8");
  return runtime;
}

export const isShownCanvas = (value: unknown): value is ShownCanvas =>
  isRecord(value) &&
  typeof value["fileId"] === "string" &&
  typeof value["module"] === "string" &&
  isCanvasTheme(value["theme"]) &&
  (value["sources"] === undefined || isRecord(value["sources"])) &&
  (value["pictures"] === undefined || isRecord(value["pictures"]));
