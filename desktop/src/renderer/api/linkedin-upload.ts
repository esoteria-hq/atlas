// LinkedIn's connections file, asked of the engine (rolodex.upload_linkedin, rolodex.linkedin_file):
// the zip LinkedIn sends opened here and its Connections.csv taken out (or that file dropped
// itself), sent as its text; a file of more than `PART_ROWS` connections goes in parts, each with
// the header and continuing the one before, so no one request holds the engine long. What each
// part landed is added up. Every Atlas on an engine takes a CSV and LinkedIn's file, so both boxes
// show wherever the engine answers, the last LinkedIn file read under its box.
import { answerOf } from "../../shared/engine-client";
import type { RolodexUploadLinkedinResult } from "../../contract/generated";
import type { LinkedInFile, LinkedInRead, Refused } from "./connectors";
import { NotAZip, textInZip } from "../lib/zip";
import type { EngineClient } from "../../shared/engine-client";
import { refusedOr } from "./csv-upload";
import type { AtlasSources } from "./sources";

/** What the engine takes of LinkedIn's file, and which files this Atlas takes. */
export type LinkedInUpload = "addLinkedInConnections" | "waysIn";

/** The most connections one request carries. */
export const PART_ROWS = 1000;
/** The file inside LinkedIn's zip. */
const CONNECTIONS = "Connections.csv";

export function linkedInSources(engine: EngineClient): Pick<AtlasSources, LinkedInUpload> {
  return {
    addLinkedInConnections: async (file): Promise<LinkedInRead | Refused> => {
      const found = await connectionsFile(file);
      if ("refused" in found) return found;
      const read: LinkedInRead = { connections: 0 };
      for (const [i, part] of partsOf(found.text).entries()) {
        let landed: RolodexUploadLinkedinResult;
        try {
          landed = await engine
            .once("rolodex.upload_linkedin", {
              name: found.name,
              text: part.text,
              continues: i > 0,
            })
            .then(answerOf);
        } catch (error) {
          return refusedOr(error);
        }
        addUp(read, landed);
      }
      return read;
    },
    waysIn: async () => ({
      csv: true,
      linkedIn: lastFile(await engine.request("rolodex.linkedin_file", {})),
    }),
  };
}

/** Connections.csv's name and text: the file itself, or out of LinkedIn's zip; refused in words
 * when the zip can't be opened or hasn't the file. */
async function connectionsFile(file: File): Promise<{ name: string; text: string } | Refused> {
  if (!/\.zip$/i.test(file.name) && !/zip/.test(file.type))
    return { name: file.name, text: await file.text() };
  try {
    const text = await textInZip(
      new Uint8Array(await file.arrayBuffer()),
      (path) => path.split("/").pop()?.toLowerCase() === CONNECTIONS.toLowerCase(),
    );
    if (text !== null) return { name: CONNECTIONS, text };
    return {
      refused: `It has no ${CONNECTIONS} in it. Ask LinkedIn for your data with Connections ticked and drop the zip it sends you.`,
    };
  } catch (error) {
    if (![NotAZip, TypeError, RangeError].some((kind) => error instanceof kind)) throw error;
    return {
      refused: "Atlas couldn't open it as a zip. Drop the zip LinkedIn sent you as it came.",
    };
  }
}

/** The text as it is when it holds no more than `PART_ROWS` connections; else its header with
 * each `PART_ROWS` rows under it, LinkedIn's notes above the header left out, and how many of the
 * file's records come before a part's rows beyond those before its own (so the engine's row
 * numbers become the file's). Records are split at line ends outside quotes. A text with no
 * LinkedIn header goes as it is, for the engine to refuse. */
function partsOf(text: string): { text: string; before: number }[] {
  const records = recordsOf(text);
  const header = records.findIndex((r) => /^first name,last name,url\b/i.test(r.trim()));
  const rows = records.slice(header + 1);
  if (header < 0 || rows.length <= PART_ROWS) return [{ text, before: 0 }];
  const parts: { text: string; before: number }[] = [];
  for (let at = 0; at < rows.length; at += PART_ROWS) {
    const part = `${records[header]}\n${rows.slice(at, at + PART_ROWS).join("\n")}\n`;
    parts.push({ text: part, before: header + at });
  }
  return parts;
}

/** The text's records, each without its line end; a line end inside quotes stays in its record.
 * Blank lines after the last record are dropped. */
function recordsOf(text: string): string[] {
  const records: string[] = [];
  let quoted = false;
  let start = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') quoted = !quoted;
    else if (c === "\n" && !quoted) {
      records.push(text.slice(start, text[i - 1] === "\r" ? i - 1 : i));
      start = i + 1;
    }
  }
  if (start < text.length) records.push(text.slice(start));
  while (records.length && !records[records.length - 1]?.trim()) records.pop();
  return records;
}

function addUp(read: LinkedInRead, landed: RolodexUploadLinkedinResult): void {
  read.connections += landed.connections;
}

function lastFile(file: { read_at: number | null; connections: number; stale: boolean }) {
  const last: LinkedInFile = {
    at: file.read_at === null ? null : new Date(file.read_at * 1000).toISOString(),
    connections: file.connections,
    stale: file.stale,
  };
  return last;
}
