import type { CanvasTheme } from "../../shared/canvas-theme";

export const appTheme = (): CanvasTheme =>
  document.documentElement.dataset.theme === "dark" ||
  document.documentElement.classList.contains("dark")
    ? "dark"
    : "light";
