// What Atlas remembers (old Atlas apps/desktop/src/renderer/lib/api/memory.ts and
// memory-controls.ts, and views/atlas/MemoryOverviewData.ts): the short overview (About you, and
// what Atlas remembers), each memory file's lines with where each came from, and what it learned
// lately. View models shaped like what the Memory page shows, read from the engine's memory files
// (`engine-memory.ts`). Each line is named by its stored words (`text`, about "the user", as the
// model reads them) and drawn in the words the engine shows the user (`shown`, said to them as
// "you"). The LLM wiki's pages never show here
// (docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md).
import { queryOptions, useQuery } from "@tanstack/react-query";
import {
  type ArchivedLine as WireArchivedLine,
  type DroppedWhy,
  type HeardFile,
  type HeardIn,
  type MemoryPointGroup,
  type MemoryPointKind,
  type MemorySource,
  RPC_ERROR_CODES,
} from "../../contract/generated";
import { EngineError } from "../../shared/engine-client";
import { kept } from "./page-copy";
import { type AtlasSources, useSources } from "./sources";

/** Where a line came from: a chat or Compose run that wrote it (by the chat's title, when it has
 * one), or the user's own words. */
export type LineSource = MemorySource;

/** What a memory in the overview is: a line about the rep, how they like Atlas to work, how they
 * write, a line about their business, how they sell, a note on one of their briefs, or the switch
 * that briefs only meetings with someone outside their company. */
export type PointKind = MemoryPointKind;

/** One memory in the overview. One the rep keeps in two places is one memory, changed in both. */
export interface MemoryPoint {
  id: string;
  /** Its words as stored. */
  text: string;
  /** Its words as the page shows them, said to the user. */
  shown: string;
  /** About you, What Atlas remembers, or Your briefs. */
  group: MemoryPointGroup;
  kind: PointKind;
  source?: LineSource | null;
  /** When it was learned or last changed (ISO). */
  at?: string | null;
  /** The words Edit starts from, when they aren't `shown` ("Founder teams" for "Who buys it:
   * Founder teams"), as shown. */
  raw?: string | null;
}

export interface MemoryOverview {
  points: MemoryPoint[];
  /** The parts Atlas couldn't read just now, by name ("Writing style"). */
  unavailable: string[];
}

/** A line by its words as stored (about "the user"), which name it in every change, and as the
 * page shows them (said to the user). */
export interface ShownLine {
  text: string;
  shown: string;
}

/** One line of a memory file. */
export interface MemoryLine extends ShownLine {
  source?: LineSource | null;
  at?: string | null;
}

/** A line that left Facts, and why. */
export interface DroppedLine {
  text: string;
  shown: string;
  why: DroppedWhy;
  /** When (ISO). */
  at: string;
  /** What a corrected line reads now, as shown. */
  toShown?: string | null;
  /** For a line Atlas moved to Archived memory to make room: what Undo hands
   * memory.restore to bring it back. */
  undo?: string | null;
}

/** Heard, not yet kept: what Atlas heard about the user in someone else's message, waiting for
 * their Keep or Dismiss. */
export interface HeardLine {
  key: string;
  /** The line Keep writes. */
  text: string;
  shown: string;
  /** The file Keep puts it in (`selling`: How you sell). */
  file: HeardFile;
  /** The message it was heard in. */
  said: string;
  /** Where it was heard: an email, Slack, another message, or Atlas's own work. */
  heardIn: HeardIn;
  /** Who wrote that message, when Atlas knows. */
  heardFrom: string | null;
  /** When it was heard (ISO). */
  at: string;
}

/** Something Atlas learned, with what it read and when. */
export interface LearnedLine {
  key: string;
  text: string;
  shown: string;
  /** The file it lives in while it is still there, from which it can be forgotten. */
  file: "about" | "context" | "preferences" | "business" | null;
  source?: LineSource | null;
  /** Which of Atlas's readers learned it, when no source is named ("a routine"). */
  reader?: string | null;
  at: string;
  /** The user's own words it was learned from (or the message it came from), when kept. */
  said?: string | null;
}

/** Every memory file, each null when Atlas couldn't read it. */
export interface MemoryFiles {
  archived: ArchivedLine[] | null;
  /** Facts (MEMORY.md's; `business` on the wire): lines Atlas can show where it read, when the
   * hourly memory upkeep last looked (ISO), when it looks again, and what left it. */
  business: {
    lines: MemoryLine[];
    rewrittenAt: string | null;
    nextAt: string | null;
    dropped: DroppedLine[];
  } | null;
  /** How you sell, field by field (`what_we_sell`, `who_buys`, …), each value as stored and as
   * shown; empty when not said. */
  selling: { key: string; value: string; shown: string }[] | null;
  /** About you (Name, What to call them, Timezone, Notes), and how full USER.md is (characters). */
  about: { lines: MemoryLine[]; used: number; cap: number } | null;
  /** Context: what the user cares about, is working on, and avoids. */
  context: MemoryLine[] | null;
  /** Preferences: every rule for how the user likes Atlas to work. */
  preferences: MemoryLine[] | null;
  /** How the rep writes: lines read from their sent mail, ones learned from their edits, and ones
   * they said themselves. */
  voice: {
    lines: string[];
    learned: { line: string; at: string | null }[];
    said: string[];
    /** How many sent emails it was read from, and when (YYYY-MM-DD). */
    readFrom: number | null;
    readOn: string | null;
    /** When it was learned (ISO): its lines are new this week from then. */
    learnedAt: string | null;
  } | null;
  learned: { lines: LearnedLine[]; heard: HeardLine[] } | null;
}

/** An archived fact with display dates; section and restore token come from the wire contract. */
export type ArchivedLine = Omit<WireArchivedLine, "at" | "moved_at"> & {
  at: string | null;
  movedAt: string;
};

/** A memory file a line lives in. */
export type MemoryFile = "about" | "context" | "preferences" | "business" | "voice";

/** A file a line can be added to. */
export type AddableFile = "about" | "context" | "preferences" | "business";

/** Why a change didn't land, as a refusal's message: the line changed since it was read, the file
 * is full, the file was changed outside Atlas, Atlas is rewriting it, the words aren't one
 * sentence, they repeat a detail the user's Vault holds, or the Vault can't be opened to check. */
const REFUSALS = [
  "changed",
  "full",
  "outside",
  "rewriting",
  "oneSentence",
  "inTheVault",
  "vaultShut",
] as const;
export type MemoryRefusal = (typeof REFUSALS)[number];

/** What every change says when the Vault refused it, whatever the change. */
export function vaultSaid(refusal: MemoryRefusal | null): string | null {
  if (refusal === "inTheVault")
    return "That's saved in your Vault, so Atlas keeps it there, not in memory. You can say where it is instead, like “My home address is in the Vault.”";
  if (refusal === "vaultShut")
    return "Your Vault can't be opened right now, so Atlas can't check this against it. Settings › Vault says why.";
  return null;
}

/** The refusal a failed change carries, or null for any other failure. */
export function refusalOf(error: unknown): MemoryRefusal | null {
  const said = error instanceof Error ? error.message : "";
  return REFUSALS.find((refusal) => refusal === said) ?? null;
}

/** The engine's own words for a memory refusal the page has none for ("Atlas doesn't keep words
 * that read as instructions to it."), or null for any other failure. */
export function refusedInWords(error: unknown): string | null {
  return error instanceof EngineError &&
    error.code === RPC_ERROR_CODES.MEMORY_REFUSED &&
    refusalOf(error) === null
    ? error.message
    : null;
}

/** The Memory reads, for what changes them to read again. */
export const MEMORY_KEY = ["memory"] as const;

export function useMemoryOverview() {
  return useQuery(memoryOverviewQuery(useSources()));
}

export const memoryOverviewQuery = (sources: Pick<AtlasSources, "memoryOverview">) =>
  queryOptions({
    queryKey: [...MEMORY_KEY, "overview"],
    queryFn: () => sources.memoryOverview(),
    ...kept,
  });

export function useMemoryFiles() {
  return useQuery(memoryFilesQuery(useSources()));
}

export const memoryFilesQuery = (sources: Pick<AtlasSources, "memoryFiles">) =>
  queryOptions({
    queryKey: [...MEMORY_KEY, "files"],
    queryFn: () => sources.memoryFiles(),
    ...kept,
  });

/** A "don't relearn" marker one Forget kept: what Atlas won't learn again until the user removes
 * it, the topic of every wording the forgotten line had, each in a few of its words. */
export interface MemoryMarker {
  id: number;
  /** Every topic, as the user reads them ("Lives Mumbai, Lives Pune"). */
  topic: string;
  /** When it was kept (ISO). */
  at: string;
}

/** What Forget did: the marker it kept, and the stores Atlas found still holding the words when
 * it checked after; none means forgotten everywhere. */
export interface Forgot {
  marker: MemoryMarker;
  stillIn: string[];
}

export function useMemoryMarkers() {
  return useQuery(memoryMarkersQuery(useSources()));
}

export const memoryMarkersQuery = (sources: Pick<AtlasSources, "memoryMarkers">) =>
  queryOptions({
    queryKey: [...MEMORY_KEY, "markers"],
    queryFn: () => sources.memoryMarkers(),
    ...kept,
  });
