// The user's people, one record each, as the pages that name people read them (ported from old
// Atlas
// apps/desktop/src/renderer/lib/rolodex.ts).
import { useEffect } from "react";
import { type QueryClient, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Relationship as PageRelationship } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { followed } from "./followed-pages";
import { type AtlasSources, useSources } from "./sources";

/** What someone is to the user, as their page says it. Unplaced (null) until Atlas can tell. */
export type PersonRelationship = Exclude<PageRelationship, "unsure"> | null;

/** Where the Rolodex files someone: a relationship's tab, one of the tabs sorting everyone else,
 * or (everyoneElse) no tab but Everyone. */
export type Band =
  | "clients"
  | "prospects"
  | "partners"
  | "investors"
  | "advisors"
  | "vendors"
  | "met"
  | "oneway"
  | "pitches"
  | "setaside"
  | "team"
  | "everyoneElse";

/** Boolean flags classifying a person in the Rolodex. */
interface PersonFlags {
  colleague?: boolean;
  /** Left out of every draft. */
  doNotContact?: boolean;
  /** Someone pitching the user. */
  pitch?: boolean;
}

/** Rolodex placement, labels, activity, and open-deal summary for a person. */
interface PersonProfile {
  /** Where Atlas filed them, when it says: the page shows them there and works out nothing. */
  band?: Band;
  /** The last time they and the user were in touch (ISO). */
  lastTouch?: string | null;
  /** The user's own labels. */
  tags?: string[];
  openDeal?: { amount: number | null; currency: string | null };
  flags?: PersonFlags;
}

export interface Person {
  /** Who they are in Atlas: links name them by it (a person may have no email). */
  id: string;
  /** Their main address, for showing ("" when they have none). */
  email: string;
  name: string | null;
  relationship: PersonRelationship;
  title?: string | null;
  company?: string | null;
  companyDomain?: string | null;
  /** Their other addresses. */
  also?: string[];
  /** Rolodex tab, last touch, labels, open deal, and flags. */
  profile?: PersonProfile;
}

export interface Reading {
  /** Atlas has read the user's mail to the end. */
  mailReadToEnd: boolean;
  /** People seen so far. */
  peopleSeen: number;
  /** People still to read. */
  stillToRead: number;
  /** What stopped reading each account it couldn't read, in the user's words. */
  problems: string[];
  /** When reading people's emails goes on after pausing at its spending limit (the user's next
   * midnight, ISO); null while it isn't paused. */
  aiPausedUntil: string | null;
}

export interface PeopleRead {
  people: Person[];
  /** How far Atlas has read; null when it isn't reading. */
  reading: Reading | null;
  /** Only the most recent people came; find reaches the rest. */
  truncated?: boolean;
}

/** The Rolodex's reads (the people, its pages, a page, a source note, History), for what changes
 * them to read again. */
export const PEOPLE_KEY = ["people"] as const;

/** Reads the Rolodex again whenever the engine says it changed: Atlas wrote or changed a page, or
 * the user undid a change. Returns the stop. */
export function readPeopleAgainOnChange(engine: EngineClient, queries: QueryClient): () => void {
  return engine.onProfileEvent("rolodex.changed", () => readPeopleAgain(queries));
}

/** Reads everything about the user's people again. */
export function readPeopleAgain(queries: QueryClient): void {
  void queries.invalidateQueries({ queryKey: PEOPLE_KEY });
}

/** The people the guests `named` are, as the pages that name people read them; until its own read
 * lands, a page draws them from a read the window holds that named them all. */
export function usePeople(named: readonly string[]) {
  const queries = useQueryClient();
  const options = peopleQuery(useSources(), named);
  return useQuery({ ...options, placeholderData: () => namedBefore(queries, askedOf(named)) });
}

function namedBefore(queries: QueryClient, asked: readonly string[]): PeopleRead | undefined {
  if (!asked.length) return undefined;
  return queries
    .getQueriesData<PeopleRead>({ queryKey: [...PEOPLE_KEY, "named"] })
    .find(([key, data]) => {
      const named: unknown = key[2];
      return data !== undefined && Array.isArray(named) && asked.every((n) => named.includes(n));
    })?.[1];
}

const askedOf = (named: readonly string[]): string[] =>
  [...new Set(named.map((guest) => guest.trim()).filter(Boolean))].sort();

export function peopleQuery(sources: Pick<AtlasSources, "people">, named: readonly string[]) {
  const asked = askedOf(named);
  return queryOptions({
    queryKey: [...PEOPLE_KEY, "named", asked],
    queryFn: () => sources.people(asked),
    enabled: asked.length > 0,
    ...followed("rolodex"),
  });
}

/** Keeps people reads fresh when `engine` announces changes. */
export function useReadPeopleOnChange(engine: EngineClient, queries: QueryClient): void {
  useEffect(() => readPeopleAgainOnChange(engine, queries), [engine, queries]);
}
