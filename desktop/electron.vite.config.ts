import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "electron-vite";
import { fileURLToPath } from "node:url";
import { brandFontPlugin } from "./brand-font";
import { rendererReact } from "./renderer-react";

export default defineConfig({
  // time-zone-probe: the utility process main forks to read the clock's zone (main/device/time-zone.ts).
  main: {
    build: {
      rollupOptions: {
        input: {
          index: "src/main/index.ts",
          "time-zone-probe": "src/main/device/time-zone-probe.ts",
        },
      },
    },
  },
  preload: {},
  renderer: {
    // shadcn/ui components import through @renderer (components.json).
    resolve: { alias: { "@renderer": fileURLToPath(new URL("./src/renderer", import.meta.url)) } },
    plugins: [brandFontPlugin(), rendererReact(), tailwindcss()],
  },
});
