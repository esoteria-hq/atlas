// The browser preview's build: the renderer as `bun run dev` builds it (react, tailwind, the
// @renderer alias) with preview/index.html as its page, so `bun run preview` serves the main window
// over the tests' fake engine and `bun run preview:build` proves it still builds. Never packaged.
import tailwindcss from "@tailwindcss/vite";
import { realpathSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import { brandFontPlugin } from "../brand-font";
import { rendererReact } from "../renderer-react";

const here = fileURLToPath(new URL(".", import.meta.url));
const desktop = fileURLToPath(new URL("..", import.meta.url));
const page = `${here}index.html`;
const port = Number(process.env.PREVIEW_PORT ?? 5180);

export default defineConfig({
  // The desktop folder is the root because Tailwind builds from the classes it finds under it.
  root: desktop,
  publicDir: `${desktop}src/renderer/public`,
  cacheDir: `${here}.vite`,
  resolve: { alias: { "@renderer": `${desktop}src/renderer` } },
  plugins: [
    brandFontPlugin(),
    rendererReact(),
    tailwindcss(),
    {
      name: "preview-page",
      configureServer(server) {
        server.middlewares.use((req, _res, next) => {
          const [path, query] = (req.url ?? "").split("?");
          if (path === "/" || path === "/index.html")
            req.url = `/preview/index.html${query ? `?${query}` : ""}`;
          next();
        });
      },
    },
  ],
  build: {
    outDir: `${here}dist`,
    emptyOutDir: true,
    rollupOptions: { input: page },
    // The renderer is one large app; the preview has no budget to keep.
    chunkSizeWarningLimit: 10_000,
  },
  server: {
    port,
    host: "127.0.0.1",
    open: !process.env.PREVIEW_PORT,
    // node_modules may be a link to another checkout's.
    fs: { allow: [desktop, realpathSync(`${desktop}node_modules`)] },
  },
});
