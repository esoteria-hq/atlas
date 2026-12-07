// A PDF preview's zoom, as a multiple of fitting the pane's width.

export const FIT = 1;
const STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3];

export const zoomIn = (zoom: number): number => STEPS.find((step) => step > zoom) ?? 3;

export const zoomOut = (zoom: number): number =>
  [...STEPS].reverse().find((step) => step < zoom) ?? 0.5;
