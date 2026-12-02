// A coding job's messages and steps for its view (the card's Open, `coding.transcript`), in the shape
// and with the cut the cloud computer's `/coding/transcript` answers
// (cloud_computer/cloud_computer/coding_receipts.py `entries`): each message's words and the tools the
// coding agent ran, each by what it acted on (`target`, its repository's paths from there), the
// newest kept. Atlas's coding agent's are OpenCode 2's messages, read here as
// the cloud computer's driver reads them (opencode.py `said`); the user's own coding agents' are
// read from their events by their program (`programs.ts`).
import type { CodingToolStep, CodingTranscriptEntry } from "../../contract/generated";
import { isRecord } from "../../shared/narrow";

/** The newest entries a transcript keeps, the most of one message's words, and of a step's title. */
export const MOST_ENTRIES = 400;
export const MOST_WORDS = 20_000;
const MOST_TITLE = 500;

/** One message as it is being read: its words so far and each tool it ran, a step's status
 * changing as its result comes. */
export interface Said {
  role: CodingTranscriptEntry["role"];
  texts: string[];
  tools: CodingToolStep[];
}

export function said(role: Said["role"], text?: string): Said {
  return { role, texts: text === undefined ? [] : [text], tools: [] };
}

export function step(tool: string, status: string, title: string): CodingToolStep {
  return { tool, status, title: title.slice(0, MOST_TITLE) };
}

/** A step's inputs that say what it acted on, the most telling first: its command, its file, its
 * search, the page it read, the skill it used, then what it was for (a helper's errand).
 * OpenCode's, Claude Code's and Codex's names alike, as the cloud computer's
 * (coding_receipts.py `target`). */
const TARGETS = [
  "command",
  "file_path",
  "filePath",
  "notebook_path",
  "pattern",
  "path",
  "url",
  "query",
  "id",
  "name",
  "description",
];

/** What a step acted on, from its own input (the command, the file); empty when none says. */
export function target(given: Record<string, unknown>): string {
  for (const key of TARGETS) {
    const value = given[key];
    if (value !== undefined && value !== null && value !== "") return String(value);
  }
  return "";
}

/** The entries with each step's paths in the job's `repository` written from it, so no job
 * folder or id shows: `/…/job-…/repo/src/app.py` as `src/app.py`, the repository itself `.`. */
export function fromRepository(
  entries: CodingTranscriptEntry[],
  repository: string,
): CodingTranscriptEntry[] {
  const root = repository.replace(/\/+$/, "");
  const bare = new RegExp(`${root.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w.-])`, "g");
  const within = (title: string) => title.replaceAll(`${root}/`, "").replace(bare, ".");
  return entries.map((entry) => ({
    ...entry,
    tools: (entry.tools ?? []).map((each) => ({ ...each, title: within(each.title) })),
  }));
}

/** The messages as entries: their words joined and cut to `MOST_WORDS`. */
export function asEntries(messages: Said[]): CodingTranscriptEntry[] {
  return messages.map(({ role, texts, tools }) => ({
    role,
    text: texts.join("\n").trim().slice(0, MOST_WORDS),
    tools,
  }));
}

/** The newest entries, and whether older ones were left out. */
export function newest(entries: CodingTranscriptEntry[]): {
  entries: CodingTranscriptEntry[];
  cut: boolean;
} {
  return { entries: entries.slice(-MOST_ENTRIES), cut: entries.length > MOST_ENTRIES };
}

/** OpenCode 2's messages (`GET /api/session/:id/message`) as entries: what it was asked, and each
 * of its replies' text and tools; a turn that ended on an error is the coding agent's, with no
 * words; anything else is left out. */
export function openCodeEntries(messages: Record<string, unknown>[]): CodingTranscriptEntry[] {
  return asEntries(
    messages.flatMap((message): Said[] => {
      const kind = message["type"];
      if (kind === "user") return [said("user", String(message["text"] ?? ""))];
      if (kind === "assistant") return [openCodeReply(message)];
      if (kind === "idle" && isRecord(message["error"])) return [said("assistant")];
      return [];
    }),
  );
}

function openCodeReply(message: Record<string, unknown>): Said {
  const reply = said("assistant");
  const content = Array.isArray(message["content"]) ? message["content"].filter(isRecord) : [];
  for (const part of content) {
    if (part["type"] === "text") reply.texts.push(String(part["text"] ?? ""));
    if (part["type"] !== "tool") continue;
    const state = isRecord(part["state"]) ? part["state"] : {};
    const given = isRecord(state["input"]) ? state["input"] : {};
    reply.tools.push(
      step(String(part["name"] ?? ""), String(state["status"] ?? ""), target(given)),
    );
  }
  return reply;
}
