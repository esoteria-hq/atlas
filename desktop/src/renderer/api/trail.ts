// The Trail: everything Atlas made, did and learned for the user, newest first, a page at a time
// (ported from old Atlas apps/desktop/src/renderer/lib/api/trail.ts).
import {
  infiniteQueryOptions,
  keepPreviousData,
  useInfiniteQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect } from "react";
import { useEngine } from "./engine-context";
import { useTrailApi } from "./engine-trail";
import { followed } from "./followed-pages";
import type {
  FinancialView,
  TrailByKind,
  TrailKind,
  TrailListParams,
  TrailUndo,
} from "../../contract/generated";
import type { CardWorth } from "./worth";

export type { TrailKind };

/** A work area, as `trail.list` takes it. */
type TrailArea = NonNullable<TrailListParams["area"]>;

/** Where a record leads: a page, or the record itself opened beside the list. */
export type Link =
  | { to: "document"; id: string }
  | { to: "file"; id: string }
  | { to: "session"; id: string }
  | { to: "memory"; tab?: string }
  | { to: "routines" }
  | { to: "meeting"; id: string }
  | { to: "person"; id: string }
  | { to: "card"; id: string }
  | { to: "settings"; tab?: string };

/** Display copy, live badge, origin marker, collapse count, and link for a Trail record. */
export interface TrailDisplay {
  /** What it was, or where it came from, in a few words. */
  detail?: string;
  /** A document being written now, or paused while being written. */
  live?: "writing" | "paused";
  /** What made or did it: a document's kind ("document:morning"), "file", "meeting", or the job
   * an action came from ("inbox-sweep", "calendar", "cron:…"). Picks its mark. */
  from?: string;
  /** How many things the one record stands for, when more than one (the rest of a day's Rolodex
   * pages, in one row). */
  covers?: number;
  link?: Link;
}

/** Boolean status flags for a Trail record. */
export interface TrailFlags {
  /** A "Got it" or a read: listed under Everything only. */
  ack?: boolean;
  /** It reached someone else in the user's name: an email sent, an invite, a reply. */
  out?: boolean;
  /** Work that went with nobody deciding it: a Result, in Home's Today's output until the user
   * has seen it. */
  wentWithoutCard?: boolean;
  /** A card that went and changed only what the user keeps with Atlas (a Rolodex delete, a skill
   * saved): it reached no one, and opens its receipt, headed Done for you. */
  doneForYou?: boolean;
  /** Not yet seen on What Atlas did: raised until the user has seen it. */
  unseen?: boolean;
}

/** Say-so attribution, inbox run result, yes word, undo handle, and work area. */
export interface TrailAttribution {
  /** Whose say-so it went on: the user's yes or question, one of their routines (by name), Atlas
   * alone, or for work that went with no card, an Auto Review rule, Always allow or Auto Review. */
  by?: { kind: TrailByKind; name?: string };
  /** An inbox read's result, read on the Trail itself. */
  inboxRun?: { status: "success" | "failed" | "skipped"; count: number };
  /** The yes word a card's yes said, where the engine's Trail knows it (an invite's "Accept"):
   * its Result says it gone through. */
  yes?: string;
  /** Its Undo (`trail.undo`): offered while the user can press it, undone once it took. Only a
   * skill the weekly review saved itself has one. */
  undo?: TrailUndo;
  /**
   * The area of Atlas's work it belongs to, as sent; `app/work/area-of.ts` ignores one it doesn't
   * know.
   */
  area?: string;
}

/** Receipt payload shown when opening a sent or done-for-you Trail record. */
export interface TrailReceipt {
  /** What went out, as it went: who to, the subject, the words (an email, an invite's note, an
   * answer). Shown on its receipt. */
  sent?: { to?: string[]; subject?: string; body: string };
  /** Where a card that went shows in its own app (its https link and the app's name), for the
   * receipt's "Open in Gmail": the card itself has left Home. */
  opens?: { url: string; app: string };
  /** The other pages such a change rewrote (a delete's ties), by name: its receipt's Also
   * changed. */
  changed?: string[];
}

/** Worth and financial figures attached to a Trail record. */
export interface TrailValue {
  /** Its door: the dollar it put in play in a book, as on the card the user said yes to, or an
   * answer, which carries none. Absent until the engine says. */
  worth?: CardWorth | "answer";
  financial?: FinancialView;
}

export interface TrailEntry {
  id: string;
  kind: TrailKind;
  /** When it happened (ISO); null when nothing on the record says. */
  at: string | null;
  text: string;
  display?: TrailDisplay;
  flags?: TrailFlags;
  attribution?: TrailAttribution;
  receipt?: TrailReceipt;
  value?: TrailValue;
}

/** How many of this month's actions in the user's name went on one say-so (none recorded: no
 * `by`). */
export interface MonthBy {
  by?: { kind: TrailByKind; name?: string };
  count: number;
}

export interface TrailPage {
  /** Live first, then newest first. */
  records: TrailEntry[];
  /** Where the next page starts (the engine's cursor, passed back as it is), or null at the start
   * of the Trail. */
  next: string | null;
  /** How many of each kind the whole Trail holds. */
  counts: Record<TrailKind, number>;
  /** What Atlas did and made today, in the user's day. */
  today: { did: number; made: number };
  /** The whole Trail's actions in the user's name this month, by say-so, whatever was read. */
  month: MonthBy[];
  /** The stores Atlas couldn't read just now, by name (files, learned, runs…); their records are
   * missing. */
  unreadable: string[];
}

export interface TrailApi {
  /** The Trail, newest first; `before` reads the page that starts there; `words` narrows it to
   * the records they find; `area` scopes it to one work area before pagination. */
  trail(before: string | null, words?: string, area?: TrailArea): Promise<TrailPage>;
  /** The user has seen these Trail records (by id): they stop being raised. */
  markTrailRead(ids: readonly string[]): Promise<void>;
}

/** The Trail, a page at a time; `fetchNextPage` reads further back. `words` narrows it to the
 * records they find, and `area` scopes it to one work area before pagination. */
export function useTrail(words = "", area?: TrailArea) {
  useTrailFollowsCards();
  return useInfiniteQuery(trailQuery(useTrailApi(), words, area));
}

function useTrailFollowsCards() {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(
    () =>
      engine.on("approval.update", ({ payload: { card } }) => {
        if (card.status !== "pending" && card.status !== "sending")
          void queries.invalidateQueries({ queryKey: ["trail"] });
      }),
    [engine, queries],
  );
}

/** The Trail's read; the whole Trail is kept in the page copy and followed (pages.changed
 * "trail"), a Find's records aren't. */
export function trailQuery(sources: Pick<TrailApi, "trail">, words = "", area?: TrailArea) {
  const find = words.trim();
  return infiniteQueryOptions({
    queryKey: ["trail", find, area ?? ""],
    queryFn: ({ pageParam }) => sources.trail(pageParam, find || undefined, area),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next,
    placeholderData: keepPreviousData,
    ...(find ? {} : followed("trail")),
  });
}

export const isQuiet = (record: TrailEntry): boolean =>
  !record.display?.live &&
  !record.flags?.out &&
  !record.value?.worth &&
  (record.kind === "learned" || record.kind === "did" || !!record.flags?.ack);
