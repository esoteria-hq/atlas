// Live data: the values of the sources a Canvas declares in its leading `atlas-canvas-sources`
// block.
import { type ReactNode, useSyncExternalStore } from "react";
import { fedSource, subscribe } from "./live-store";
import { placed } from "./place";

export type SourceJson =
  string | number | boolean | null | SourceJson[] | { [key: string]: SourceJson };

export interface LiveSource<T = SourceJson> {
  value: T | null;
  /** When the value came, as the reader's clock shows it; empty for the snapshot written. */
  asOf: string;
  fresh: boolean;
  error?: string;
}

const asOfWords = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });

/** The source's newest value, its snapshot until one comes; redraws when it changes. */
export function useSource<T = SourceJson>(id: string): LiveSource<T>;
export function useSource(id: string): LiveSource {
  const source = useSyncExternalStore(subscribe, () => fedSource(id));
  if (source === undefined)
    return { value: null, asOf: "", fresh: false, error: `No live data for ${id} yet.` };
  return {
    value: source.value,
    asOf: source.asOf === null ? "" : asOfWords(source.asOf),
    fresh: source.asOf !== null,
  };
}

export function SourceStamp(props: { source: LiveSource<unknown> }): ReactNode {
  return (
    <span className="ac-stamp" {...placed(props)}>
      {props.source.fresh ? `As of ${props.source.asOf}` : "Numbers as written"}
    </span>
  );
}
