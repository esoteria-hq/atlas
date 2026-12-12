// Shared types for the floating macOS drag-to-allow permission coach window.
import type { GrantKey } from "./bridge";

/** The four macOS Privacy & Security list permissions that accept dragging Atlas.app directly. */
const COACH_GRANT_KEYS = [
  "accessibility",
  "input_monitoring",
  "screen_recording",
  "full_disk_access",
] as const;

export type CoachGrantKey = (typeof COACH_GRANT_KEYS)[number];

export const isCoachGrantKey = (key: GrantKey): key is CoachGrantKey =>
  (COACH_GRANT_KEYS as readonly string[]).includes(key);

export interface CoachStep {
  key: CoachGrantKey;
  title: string;
  why: string;
  reopens: boolean;
}

export interface CoachView {
  visible: boolean;
  steps: readonly CoachStep[];
  index: number;
  granted: readonly CoachGrantKey[];
  justGranted: CoachGrantKey | null;
  completed: boolean;
  appName: string;
  canDrag: boolean;
}

export type CoachAction =
  { kind: "dismiss" } | { kind: "next" } | { kind: "reopen" } | { kind: "open-pane" };
