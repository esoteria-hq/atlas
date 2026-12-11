// The website's build: the renderer as the desktop builds it (react, tailwind, the @renderer
// alias) with web/index.html as its page, every file under /web/ where the gateway serves it
// (atlas/gateway/website.py). `bun run web:build` writes web/dist, which scripts/release.py packs.
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import { brandFontPlugin } from "../brand-font";
import { rendererReact } from "../renderer-react";

const here = fileURLToPath(new URL(".", import.meta.url));
const desktop = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig({
  // The desktop folder is the root because Tailwind builds from the classes it finds under it.
  root: desktop,
  base: "/web/",
  publicDir: `${desktop}src/renderer/public`,
  cacheDir: `${here}.vite`,
  resolve: { alias: { "@renderer": `${desktop}src/renderer` } },
  plugins: [brandFontPlugin(), rendererReact(), tailwindcss()],
  build: {
    outDir: `${here}dist`,
    emptyOutDir: true,
    rollupOptions: { input: `${here}index.html` },
    chunkSizeWarningLimit: 10_000,
  },
});
