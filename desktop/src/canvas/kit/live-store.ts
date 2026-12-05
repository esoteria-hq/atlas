// The values the window hands a Canvas for its live sources and pictures; not exported to a Canvas.
import type { SourceJson } from "./sources";

/** A source's value as the window hands it; `asOf` in seconds, null for the written snapshot. */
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

export function feedSources(sources: Record<string, FedSource>): void {
  fed = { ...fed, ...sources };
  changed();
}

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
