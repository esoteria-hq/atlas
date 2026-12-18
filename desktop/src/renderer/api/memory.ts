// What Atlas remembers, as the Memory page shows it (ported from old Atlas
// apps/desktop/src/renderer/lib/api/memory.ts).
// The LLM wiki's pages never show here
// (docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md).
import { queryOptions, useQuery } from "@tanstack/react-query";
import {
  type AddableFile,
  type ArchivedLine as WireArchivedLine,
  type DroppedWhy,
  type HeardFile,
  type HeardIn,
  type MemoryFile,
  type MemoryImportCommitItem,
  type MemoryImportCommitResult,
  type MemoryImportPreviewResult,
  type MemoryImportSource,
  type MemoryPointGroup,
  type MemoryPointKind,
  type MemorySource,
  RPC_ERROR_CODES,
  type VoiceRefreshStatus,
} from "../../contract/generated";
import { EngineError } from "../../shared/engine-client";
import { useMemoryApi } from "./engine-memory";
import { kept } from "./page-copy";

/** Where a line came from: a chat or Compose run that wrote it (by the chat's title, when it has
 * one), or the user's own words. */
export type LineSource = MemorySource;

/** What a memory in the overview is: a line about the user, how they like Atlas to work, how they
 * write, their business, how they sell, a note on a brief, or the outside-meetings-only brief
 * switch. */
export type PointKind = MemoryPointKind;

/** One memory in the overview; one the user keeps in two places is one memory, changed in both. */
export interface MemoryPointItem {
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
  points: MemoryPointItem[];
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
export interface MemoryLineItem extends ShownLine {
  source?: LineSource | null;
  at?: string | null;
}

/** A line that left Facts, and why. */
export interface DroppedLineItem {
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
export interface HeardLineItem {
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
export interface LearnedLineItem {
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
  archived: ArchivedLineItem[] | null;
  /** Facts (MEMORY.md's; `business` on the wire): lines Atlas can show where it read, when the
   * hourly memory upkeep last looked (ISO), when it looks again, and what left it. */
  business: {
    lines: MemoryLineItem[];
    rewrittenAt: string | null;
    nextAt: string | null;
    dropped: DroppedLineItem[];
  } | null;
  /** How you sell, field by field (`what_we_sell`, `who_buys`, …), each value as stored and as
   * shown; empty when not said. */
  selling: { key: string; value: string; shown: string }[] | null;
  /** About you (Name, What to call them, Timezone, Notes), and how full USER.md is (characters). */
  about: { lines: MemoryLineItem[]; used: number; cap: number } | null;
  /** Context: what the user cares about, is working on, and avoids. */
  context: MemoryLineItem[] | null;
  /** Preferences: every rule for how the user likes Atlas to work. */
  preferences: MemoryLineItem[] | null;
  /** How the user writes: lines read from their sent mail, ones learned from their edits, and ones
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
  learned: { lines: LearnedLineItem[]; heard: HeardLineItem[] } | null;
}

/** An archived fact with display dates; section and restore token come from the wire contract. */
export type ArchivedLineItem = Omit<WireArchivedLine, "at" | "moved_at"> & {
  at: string | null;
  movedAt: string;
};

export type { AddableFile, MemoryFile, VoiceRefreshStatus };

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

export interface MemoryApi {
  /** What Atlas keeps in mind: About you, and what it remembers. */
  memoryOverview(): Promise<MemoryOverview>;
  /** Changes a memory wherever Atlas keeps it; a refusal rejects with a `MemoryRefusal`. */
  editMemory(id: string, text: string): Promise<void>;
  /** Removes a memory wherever Atlas keeps it; resolves with what puts it back. */
  removeMemory(id: string): Promise<string>;
  restoreMemory(undo: string): Promise<void>;
  /** Every memory file, line by line. */
  memoryFiles(): Promise<MemoryFiles>;
  /** Adds a line; "already" when the file has it. A refusal rejects with a `MemoryRefusal`. */
  addLine(file: AddableFile, text: string): Promise<"added" | "already">;
  /** Corrects a line in its file; resolves with what puts the old line back, where it can be (Your
   * voice). A refusal rejects with a `MemoryRefusal`. */
  fixLine(file: MemoryFile, from: string, to: string): Promise<string | null>;
  /** Removes a line from its file (Your voice's "Not me"); resolves with what puts it back, or
   * null when the line was already gone. */
  removeLine(file: MemoryFile, text: string): Promise<string | null>;
  /** Forgets a line's words everywhere Atlas keeps them, keeping a "don't relearn" marker; no
   * Undo. */
  forgetEverywhere(text: string): Promise<Forgot>;
  /** The "don't relearn" markers Forget kept. */
  memoryMarkers(): Promise<MemoryMarkerItem[]>;
  /** Removes a marker: Atlas may learn that topic again. */
  removeMarker(id: number): Promise<void>;
  restoreLine(file: MemoryFile, undo: string): Promise<void>;
  /** One of How you sell's answers; empty clears it. */
  saveSelling(key: string, value: string): Promise<void>;
  /** Keeps a line Atlas heard from someone else (by its key): it enters its file, still theirs.
   * A refusal rejects with a `MemoryRefusal`. */
  keepHeard(key: string): Promise<void>;
  /** Takes a line Atlas heard off Heard, not yet kept. */
  dismissHeard(key: string): Promise<void>;
  /** Refreshes Your voice on demand from sent mail and draft edits. */
  refreshVoice(): Promise<VoiceRefreshStatus>;
  /** Parses and scrubs a ChatGPT, Claude, Grok, or pasted memory export for review. */
  importPreview?(source: MemoryImportSource, rawText: string): Promise<MemoryImportPreviewResult>;
  /** Saves user-approved imported memory items with forget and PCI guards. */
  importCommit?(
    source: MemoryImportSource,
    items: readonly MemoryImportCommitItem[],
  ): Promise<MemoryImportCommitResult>;
}

/** The Memory reads, for what changes them to read again. */
export const MEMORY_KEY = ["memory"] as const;

export function useMemoryOverview() {
  return useQuery(memoryOverviewQuery(useMemoryApi()));
}

export const memoryOverviewQuery = (sources: Pick<MemoryApi, "memoryOverview">) =>
  queryOptions({
    queryKey: [...MEMORY_KEY, "overview"],
    queryFn: () => sources.memoryOverview(),
    ...kept,
  });

export function useMemoryFiles() {
  return useQuery(memoryFilesQuery(useMemoryApi()));
}

export const memoryFilesQuery = (sources: Pick<MemoryApi, "memoryFiles">) =>
  queryOptions({
    queryKey: [...MEMORY_KEY, "files"],
    queryFn: () => sources.memoryFiles(),
    ...kept,
  });

/** A "don't relearn" marker one Forget kept: what Atlas won't learn again until the user removes
 * it, the topic of every wording the forgotten line had, each in a few of its words. */
export interface MemoryMarkerItem {
  id: number;
  /** Every topic, as the user reads them ("Lives Mumbai, Lives Pune"). */
  topic: string;
  /** When it was kept (ISO). */
  at: string;
}

/** What Forget did: the marker it kept, and the stores Atlas found still holding the words when
 * it checked after; none means forgotten everywhere. */
export interface Forgot {
  marker: MemoryMarkerItem;
  stillIn: string[];
}

export function useMemoryMarkers() {
  return useQuery(memoryMarkersQuery(useMemoryApi()));
}

export const memoryMarkersQuery = (sources: Pick<MemoryApi, "memoryMarkers">) =>
  queryOptions({
    queryKey: [...MEMORY_KEY, "markers"],
    queryFn: () => sources.memoryMarkers(),
    ...kept,
  });
