// The Trail (old Atlas apps/desktop/src/renderer/lib/api/trail.ts and views/atlas/TrailData.ts):
// everything Atlas made, did and learned for the rep, newest first, a page at a time. View models
// shaped like what the page shows.
import {
  infiniteQueryOptions,
  keepPreviousData,
  useInfiniteQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect } from "react";
import { useEngine } from "./engine-context";
import { followed } from "./followed-pages";
import { type AtlasSources, useSources } from "./sources";
import type { FinancialView, TrailByKind, TrailUndo } from "../../contract/generated";
import type { Worth } from "./worth";

export type TrailKind = "made" | "did" | "learned";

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

export interface TrailRecord {
  id: string;
  kind: TrailKind;
  /** When it happened (ISO); null when nothing on the record says. */
  at: string | null;
  text: string;
  /** What it was, or where it came from, in a few words. */
  detail?: string;
  /** A document being written now, or paused while being written. */
  live?: "writing" | "paused";
  /** What made or did it: a document's kind ("document:morning"), "file", "meeting", or the job
   * an action came from ("inbox-sweep", "calendar", "cron:…"). Picks its mark. */
  from?: string;
  link?: Link;
  /** A "Got it" or a read: listed under Everything only. */
  ack?: boolean;
  /** An inbox read's result, read on the Trail itself. */
  inboxRun?: { status: "success" | "failed" | "skipped"; count: number };
  /** It reached someone else in the rep's name: an email sent, an invite, a reply. */
  out?: boolean;
  /** Whose say-so it went on: the user's click, spoken or typed yes, their own question (an answer) or
   * request, one of their routines (by name), Atlas alone, or, for work that went with no card,
   * one of their Auto Review rules (its sentence), their Always allow (the account) or Auto Review.
   */
  by?: { kind: TrailByKind; name?: string };
  /** Work that went with nobody deciding it: a Result, in Home's Today's output until the user
   * has seen it. */
  wentWithoutCard?: boolean;
  /** A card that went and changed only what the user keeps with Atlas (a Rolodex delete, a skill
   * saved): it reached no one, and opens its receipt, headed Done for you. */
  doneForYou?: boolean;
  /** The other pages such a change rewrote (a delete's ties), by name: its receipt's Also
   * changed. */
  changed?: string[];
  /** Its door (the month line counts money in play): the dollar it put in play in
   * a book, with what it rests on and how it was worked out, the same as on the card the rep said
   * yes to; or an answer, which carries none. Absent until the engine says (ESO-90). */
  worth?: Worth | "answer";
  financial?: FinancialView;
  /** What went out, as it went: who to, the subject, the words (an email, an invite's note, an
   * answer). Shown on its receipt. */
  sent?: { to?: string[]; subject?: string; body: string };
  /** Where a card that went shows in its own app (its https link and the app's name), for the
   * receipt's "Open in Gmail": the card itself has left Home. */
  opens?: { url: string; app: string };
  /** Not yet seen on What Atlas did: raised until the rep has seen it. */
  unseen?: boolean;
  /** How many things the one record stands for, when more than one (the rest of a day's Rolodex
   * pages, in one row). */
  covers?: number;
  /** The yes word a card's yes said, where the engine's Trail knows it (an invite's "Accept"):
   * its Result says it gone through. */
  yes?: string;
  /** Its Undo (`trail.undo`): offered while the user can press it, undone once it took. Only a
   * skill the weekly review saved itself has one. */
  undo?: TrailUndo;
  /** The area of Atlas's work it belongs to, once the engine says (FIX-SPEC-R6 engine ask 3);
   * kept as sent and read by `app/work/area-of.ts`, which ignores one it does not know. */
  area?: string;
}

/** How many of this month's actions in the user's name went on one say-so (none recorded: no
 * `by`). */
export interface MonthBy {
  by?: { kind: TrailByKind; name?: string };
  count: number;
}

export interface TrailPage {
  /** Live first, then newest first. */
  records: TrailRecord[];
  /** Where the next page starts (the engine's cursor, passed back as it is), or null at the start
   * of the Trail. */
  next: string | null;
  /** How many of each kind the whole Trail holds. */
  counts: Record<TrailKind, number>;
  /** What Atlas did and made today, in the rep's day. */
  today: { did: number; made: number };
  /** The whole Trail's actions in the user's name this month, by say-so, whatever was read. */
  month: MonthBy[];
  /** The stores Atlas couldn't read just now, by name (files, learned, runs…); their records are
   * missing. */
  unreadable: string[];
}

/** The Trail, a page at a time; `fetchNextPage` reads further back. `words` narrows it to the
 * records they find, the last list shown while those are read. */
export function useTrail(words = "") {
  useTrailFollowsCards();
  return useInfiniteQuery(trailQuery(useSources(), words));
}

/** A card that settles (it went, failed, or was dismissed) is something Atlas did: the Trail is
 * read again then, as no profile event says so (live 2026-11-03 a send showed in What Atlas did
 * only after a reload). */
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
export function trailQuery(sources: Pick<AtlasSources, "trail">, words = "") {
  const find = words.trim();
  return infiniteQueryOptions({
    queryKey: ["trail", find],
    queryFn: ({ pageParam }) => sources.trail(pageParam, find || undefined),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next,
    placeholderData: keepPreviousData,
    ...(find ? {} : followed("trail")),
  });
}
