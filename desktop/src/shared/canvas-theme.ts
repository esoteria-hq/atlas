// The theme a Canvas is drawn in: the app's, which the kit's tokens follow (desktop/src/canvas).

export type CanvasTheme = "light" | "dark";

export const isCanvasTheme = (value: unknown): value is CanvasTheme =>
  value === "light" || value === "dark";
