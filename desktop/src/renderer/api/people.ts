// The user's people (old Atlas apps/desktop/src/renderer/lib/rolodex.ts and lib/api/crm.ts):
// everyone they work with, one record each, as the pages that name people read them (the Calendar,
// a meeting's people, ⌘K), and the key every Rolodex read sits under, read again whenever the
// engine says the Rolodex changed (the page list once the engine follows it, pages.changed
// "rolodex"). The Rolodex's own pages are rolodex-pages.ts.
import { type QueryClient, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Relationship as PageRelationship } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { followed } from "./followed-pages";
import { type AtlasSources, useSources } from "./sources";

/** What someone is to the user, as their page says it. Unplaced (null) until Atlas can tell. */
export type Relationship = Exclude<PageRelationship, "unsure"> | null;

/** Atlas's guess at what someone is, without proof, and the words behind it: a one-tap suggestion
 * while nobody says what they are. */
export interface Guess {
  relationship: Exclude<Relationship, null>;
  quote: string | null;
}

/** What a relationship rests on, and where it was found: your CRM among them. */
export interface Evidence {
  kind: "invoice" | "payment" | "contract" | "deal" | "thread" | "crm";
  from?: "mail" | "meeting" | "file" | "record" | "crm";
}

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

export interface Person {
  /** Who they are in Atlas: links name them by it (a person may have no email). */
  id: string;
  /** Their main address, for showing ("" when they have none). */
  email: string;
  name: string | null;
  /** Where Atlas filed them, when it says: the page shows them there and works out nothing. */
  band?: Band;
  title?: string | null;
  company?: string | null;
  companyDomain?: string | null;
  relationship: Relationship;
  /** How it stands: a deal being negotiated, a former client, a deal won or lost, dead, a
   * relationship gone dormant. */
  status?: "active" | "negotiating" | "former" | "won" | "lost" | "dead" | "dormant" | null;
  /** Atlas's first read of them, for a pitch. */
  summary?: string | null;
  /** Who owes what next, in Atlas's words: "You owe the pilot scope". */
  openLoop?: string | null;
  /** The last time they and the rep were in touch (ISO). */
  lastTouch?: string | null;
  /** When they last met (a meeting that was held; ISO). */
  lastMetAt?: string | null;
  /** Quiet twelve days or more after both had written, when Atlas says; else worked out here. */
  goingCold?: boolean;
  /** Atlas met them but can't yet tell what they are. */
  met?: boolean;
  /** Someone who wrote in with something live to answer, whom Atlas can't place yet. */
  actionable?: boolean;
  unsorted?: boolean;
  /** False when Atlas isn't sure of the relationship it found. */
  relationshipConfident?: boolean;
  /** The rep said what they are. */
  relationshipByRep?: boolean;
  /** Atlas's guess while nobody says what they are, until the rep takes it or says no. */
  guess?: Guess | null;
  evidence?: Evidence[];
  nextStep?: string | null;
  /** YYYY-MM-DD. */
  nextStepDue?: string | null;
  /** Whose move the next step is. */
  nextStepWhose?: "user" | "them" | null;
  openAmount?: number | null;
  openCurrency?: string | null;
  strength?: number | null;
  colleague?: boolean;
  teammate?: boolean;
  /** Left out of every draft. */
  doNotContact?: boolean;
  /** Their other addresses. */
  also?: string[];
  /** The rep's own labels. */
  tags?: string[];
  /** False when only one side has written. */
  twoWay?: boolean | null;
  lastOutreachAt?: string | null;
  lastEngagedAt?: string | null;
  /** Someone pitching the rep. */
  pitch?: boolean;
}

export interface Reading {
  /** Atlas has read the rep's mail to the end. */
  mailReadToEnd: boolean;
  /** People seen so far. */
  peopleSeen: number;
  /** People still to read. */
  stillToRead: number;
  /** What stopped reading each account it couldn't read, in the rep's words. */
  problems: string[];
  /** When reading people's emails goes on after pausing at its spending limit (the rep's next
   * midnight, ISO); null while it isn't paused. */
  aiPausedUntil: string | null;
}

export interface PeopleRead {
  people: Person[];
  /** How far Atlas has read; null when it isn't reading. */
  reading: Reading | null;
  /** Only the most recent people came; find reaches the rest. */
  truncated?: boolean;
  /** Everyone's open deals, each deal once, summed per currency (dollars first), as the engine
   * counts them; absent where nothing counted them (then the page adds people's dollars). */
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

/** The people the guests `named` are (each an address or a name as a calendar lists them), as
 * the pages that name people read them; nothing is asked for no one. Until its own read lands, a
 * page draws them from a read the window holds that named them all: a meeting's page opens with
 * its people from the Calendar's month (ESO-484). */
export function usePeople(named: readonly string[]) {
  const queries = useQueryClient();
  const options = peopleQuery(useSources(), named);
  return useQuery({ ...options, placeholderData: () => namedBefore(queries, askedOf(named)) });
}

/** A people read the window holds that named everyone `asked` names. */
function namedBefore(queries: QueryClient, asked: readonly string[]): PeopleRead | undefined {
  if (!asked.length) return undefined;
  return queries
    .getQueriesData<PeopleRead>({ queryKey: [...PEOPLE_KEY, "named"] })
    .find(([key, data]) => {
      const named: unknown = key[2];
      return data !== undefined && Array.isArray(named) && asked.every((n) => named.includes(n));
    })?.[1];
}

/** Each guest `named` once, in order: what a people read asks for. */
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
