// The renderer's React build, shared by the app, the website, the preview and the renderer's tests:
// React's compiler memoizes every component and hook, so a window re-renders only what a change
// touches.
import react from "@vitejs/plugin-react";
import type { PluginOption } from "vite";

export const rendererReact = (): PluginOption[] => [
  react({ babel: { plugins: ["babel-plugin-react-compiler"] } }),
];
