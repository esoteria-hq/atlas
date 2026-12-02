// The kit, as a Canvas imports it: `import { Page, Metrics } from "atlas/canvas"`. Its blocks
// follow the design of Grok Bot's Pages kit as PR #166 records it, written here
// (docs/adr/2026-10-29-canvases-use-our-own-kit.md).
export type {
  ChangeEvent,
  CSSProperties,
  FocusEvent,
  FormEvent,
  KeyboardEvent,
  MouseEvent,
  PointerEvent,
  ReactNode,
  RefObject,
  SyntheticEvent,
} from "react";
export { Fragment, useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
export * from "./calendar";
export * from "./charts";
export * from "./controls";
export * from "./diagrams";
export * from "./layout";
export * from "./lists";
export * from "./math";
export * from "./media";
export * from "./people";
export * from "./sources";
export * from "./table";
export * from "./text";
export { useCanvasTheme } from "./theme";
export type { CanvasDataViz, CanvasPalette, CanvasTheme } from "./theme";
