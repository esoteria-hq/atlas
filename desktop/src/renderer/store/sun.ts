// Where the sun stands over the page, in pixels of the sheet: Atlas is up there while nobody is
// talking to them (app/shell/AtlasSun.tsx). Said by components/orb/SunWay.tsx.
import { atom } from "nanostores";

interface SunPlace {
  readonly x: number;
  readonly y: number;
  /** 0 over a page's head to 1 over Home. */
  readonly near: number;
  /** 0 by day to 1 at night. */
  readonly night: number;
  /** 0 with the sun high to 1 as it rises and sets. */
  readonly low: number;
}

/** Null until the page has been measured. */
export const $sun = atom<SunPlace | null>(null);
