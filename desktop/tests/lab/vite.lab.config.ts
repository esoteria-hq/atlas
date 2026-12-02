// The capsule lab's build (FIX-SPEC-PILL P0): the lab page and the real capsule, as the app's
// renderer builds them (React's compiler, the @renderer alias, the renderer's public files such as
// the mic's worklet), into atlas-agent/.verify/capsule-lab/ (git-ignored), opened from a file.
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import { rendererReact } from "../../renderer-react";

const here = fileURLToPath(new URL(".", import.meta.url));
const desktop = fileURLToPath(new URL("../..", import.meta.url));

export default defineConfig({
  root: here,
  base: "./",
  publicDir: `${desktop}src/renderer/public`,
  cacheDir: `${here}.vite`,
  resolve: { alias: { "@renderer": `${desktop}src/renderer` } },
  plugins: [rendererReact()],
  build: {
    outDir: `${desktop}../.verify/capsule-lab`,
    emptyOutDir: true,
    rollupOptions: { input: `${here}capsule-lab.html` },
    chunkSizeWarningLimit: 10_000,
    // One file: a page opened from file:// loads no module chunks across folders.
    assetsInlineLimit: 0,
  },
});
