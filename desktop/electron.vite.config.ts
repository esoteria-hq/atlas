import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "electron-vite";
import { fileURLToPath } from "node:url";
import { rendererReact } from "./renderer-react";

export default defineConfig({
  main: {},
  preload: {},
  renderer: {
    // shadcn/ui components import through @renderer (components.json).
    resolve: { alias: { "@renderer": fileURLToPath(new URL("./src/renderer", import.meta.url)) } },
    plugins: [rendererReact(), tailwindcss()],
  },
});
