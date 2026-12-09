// Navigation section registry and takeover / returnable sets shared by lib/, store/, and app/.
import type { ComponentType } from "react";

export type PageView =
  | { loads: "first-chunk"; view: ComponentType }
  | { loads: "lazy"; view: () => Promise<ComponentType> };

/** Every place the window can go, each added by the `page.ts` that draws it:
 * `declare module "../../lib/nav-places" { interface Places { calendar: typeof pages.calendar } }`. */
export interface Places {
  [id: string]: PageView;
}

export type Section = keyof {
  [K in keyof Places as string extends K ? never : number extends K ? never : K]: Places[K];
};

/** Takeovers: no rail, no bar, no swipe or Escape-back, and never a place Back returns to. */
export const TAKEOVERS: readonly Section[] = [
  "onboarding",
  "grants",
  "signedOut",
  "plan",
  "settingUpHere",
  "connectElsewhere",
];

/** Sections a window reload can land back on (every non-takeover page and detail screen). */
export const RETURNABLE_SECTIONS: readonly Section[] = [
  "home",
  "approvals",
  "work",
  "sales",
  "marketing",
  "finance",
  "operations",
  "make",
  "calendar",
  "rolodex",
  "routines",
  "trail",
  "connectors",
  "settings",
  "documents",
  "memory",
  "session",
  "meeting",
  "person",
  "company",
  "deal",
  "topic",
];
