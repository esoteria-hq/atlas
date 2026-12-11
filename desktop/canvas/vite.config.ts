// The Canvas runtime (src/canvas/runtime.tsx): React, ReactDOM and the kit as one script, which a
// Canvas's sealed frame carries inline. `bun run canvas:build` writes out/canvas/runtime.js, which
// main reads (src/main/canvas-frames.ts) and the packaged app carries under out/.
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import { brandFontPlugin } from "../brand-font";

const desktop = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig({
  root: desktop,
  plugins: [brandFontPlugin()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: `${desktop}out/canvas`,
    emptyOutDir: true,
    lib: {
      entry: `${desktop}src/canvas/runtime.tsx`,
      formats: ["iife"],
      name: "AtlasCanvasRuntime",
      fileName: () => "runtime.js",
    },
  },
});
