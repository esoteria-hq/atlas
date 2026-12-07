import type { CanvasTheme } from "../../shared/canvas-theme";

export const appTheme = (): CanvasTheme =>
  document.documentElement.classList.contains("dark") ? "dark" : "light";
