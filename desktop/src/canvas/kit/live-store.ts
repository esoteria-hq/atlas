// The values the window hands a Canvas for its live sources and pictures (.scratch/live-pages):
// fed by the runtime alone (from the page as served, then the window's messages), read by the kit's
// `useSource` and `Image`. Not exported to a Canvas: a Canvas reads values, it never sets them.
import type { SourceJson } from "./sources";

/** A source's value as the window hands it: the value, and when it came in seconds (null for the
 * snapshot the Canvas was written with). */
export interface FedSource {
  value: SourceJson;
  asOf: number | null;
}

let fed: Record<string, FedSource> = {};
let pictures: Record<string, string> = {};
const listeners = new Set<() => void>();

const changed = () => {
  for (const listener of listeners) listener();
};

/** The sources' newest values, added to those held. */
export function feedSources(sources: Record<string, FedSource>): void {
  fed = { ...fed, ...sources };
  changed();
}

/** The Canvas's pictures as `data:` addresses, by name. */
export function feedPictures(given: Record<string, string>): void {
  pictures = { ...pictures, ...given };
  changed();
}

export const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};

export const fedSource = (id: string): FedSource | undefined => fed[id];

export const fedPicture = (name: string): string | undefined => pictures[name];
