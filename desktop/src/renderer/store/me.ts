// Who the user is. For a face: whatever a page calls them (their name, "You", one of their
// addresses), they have one. And kept on this computer, so they have their own name and face before
// Atlas answers, or with it out of reach. The rail tells it, since it always knows
// (app/shell/RailMenus.tsx).
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect } from "react";
import { isRecord, isString } from "../../shared/narrow";
import { keep, readKept } from "./kept";

interface Me {
  name: string;
  initials: string;
  /** Every other name a page has for them, in lowercase. */
  also: ReadonlySet<string>;
}

export const $me = atom<Me | null>(null);

export const calledMe = (me: Me | null, name: string): boolean =>
  !!me && me.also.has(name.trim().toLowerCase());

export function useTellMe(name: string, initials: string, also: readonly string[]): void {
  const said = also.join("\n");
  useEffect(() => {
    const names = ["You", name, ...said.split("\n")].filter(Boolean);
    $me.set({ name, initials, also: new Set(names.map((one) => one.toLowerCase())) });
  }, [name, initials, said]);
}

/** What Atlas last said of the user: their name, and the address they work from. */
interface LastKnown {
  name: string;
  email: string | null;
}

const KEY = "atlas.me";

function readLastKnown(): LastKnown | null {
  try {
    const read: unknown = JSON.parse(readKept(KEY) ?? "null");
    if (!isRecord(read) || !isString(read.name)) return null;
    return { name: read.name, email: isString(read.email) ? read.email : null };
  } catch {
    return null;
  }
}

const $lastKnown = atom<LastKnown | null>(null);

export function rememberMe(last: LastKnown): void {
  keep(KEY, JSON.stringify(last));
  $lastKnown.set(last);
}

/** The user as Atlas says them now, or while it hasn't, as it last did. */
export function useLastKnown(now: LastKnown | null): LastKnown | null {
  const last = useStore($lastKnown);
  const name = now?.name;
  const email = now?.email ?? null;
  useEffect(() => {
    if (name === undefined) $lastKnown.set(readLastKnown());
    else rememberMe({ name, email });
  }, [name, email]);
  return now ?? last;
}

export function forgetMe(): void {
  keep(KEY, null);
  $lastKnown.set(null);
  $me.set(null);
}
