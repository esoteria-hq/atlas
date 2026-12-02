import type { CanvasTheme } from "../../shared/canvas-theme";

/** The app's theme: dark when the window is marked so, else light. */
export const appTheme = (): CanvasTheme =>
  document.documentElement.classList.contains("dark") ? "dark" : "light";
