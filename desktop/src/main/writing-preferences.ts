import { writingEdge } from "../preload/edges/writing";
import { answer } from "./answer";
import { isRecord } from "../shared/narrow";
import type { WritingDraft } from "../shared/writing-preferences";
import { readConnection } from "./connection";
import { forgetWriting, readWriting, writeWriting } from "./desktop-state";
import { signInOf } from "./whose-sign-in";

const OFF: WritingDraft = { apps: "", spellings: "" };
const DAY = "(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)";
const CORRECTED_DAY = new RegExp(
  `(?<!\\S)${DAY},[ \\t]+(?:sorry|I mean),[ \\t]+(?=${DAY}(?:\\s|[.,!?](?=\\s|$)|$))`,
  "gi",
);

const MAX_TEXT = 16_384;
const MAX_APPS = 32;
const MAX_SPELLINGS = 64;
const MAX_NAME = 80;
const visible = (word: string) =>
  word.length <= MAX_NAME && /[\p{L}\p{N}]/u.test(word) && !/[\p{C}\p{Zl}\p{Zp}]/u.test(word);
const lines = (text: string) =>
  text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

interface Choices {
  draft: WritingDraft;
  apps: Set<string>;
  spellings: Map<string, string>;
}

function parse(raw: unknown): Choices | string {
  if (
    !isRecord(raw) ||
    typeof raw.apps !== "string" ||
    typeof raw.spellings !== "string" ||
    raw.apps.length > 4096 ||
    raw.spellings.length > MAX_TEXT
  )
    return "Check the length of your app names and spellings.";
  const names = lines(raw.apps);
  if (names.length > MAX_APPS) return `Use up to ${MAX_APPS} apps.`;
  const apps = new Set<string>();
  for (const name of names) {
    if (!visible(name) || name.includes("*"))
      return `Use exact app names up to ${MAX_NAME} characters each.`;
    const key = name.toLowerCase();
    if (apps.has(key)) return "List each app once.";
    apps.add(key);
  }

  const pairs = lines(raw.spellings);
  if (pairs.length > MAX_SPELLINGS) return `Use up to ${MAX_SPELLINGS} spellings.`;
  const spellings = new Map<string, string>();
  for (const [at, pair] of pairs.entries()) {
    const [from, to, extra] = pair.split(/[=]>|→/).map((part) => part.trim());
    if (!from || !to || extra !== undefined || !visible(from) || !visible(to))
      return `Check spelling ${at + 1}. Use words => spelling, up to ${MAX_NAME} characters each.`;
    const key = from.toLowerCase();
    if (spellings.has(key)) return `Check spelling ${at + 1}. List each phrase once.`;
    spellings.set(key, to);
  }
  return { draft: { apps: names.join("\n"), spellings: pairs.join("\n") }, apps, spellings };
}

// Only paragraph-leading fillers and a correction between two weekdays are safe to remove.
function polished(text: string, spellings: Map<string, string>): string {
  const clean = text
    .replace(/^([ \t]*)(?:[Uu]m|[Uu]h),[ \t]+(?=\p{Lu})/gmu, "$1")
    .replace(CORRECTED_DAY, "");
  if (spellings.size === 0) return clean;
  // Match all the user's phrases in one pass, so a replacement can't start another replacement.
  const phrases = [...spellings.keys()]
    .sort((a, b) => b.length - a.length)
    .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("|");
  const words = new RegExp(
    `(?<![^\\s(“"])(?:${phrases})(?=$|\\s|[)”"]|[.,;:!?](?=$|[\\s)”"]))`,
    "giu",
  );
  const next = clean.replace(words, (match) => spellings.get(match.toLowerCase()) ?? match);
  return next.length <= MAX_TEXT ? next : text;
}

export function writingPreferences({
  platform,
  owner,
  path,
}: {
  platform: string;
  owner: () => string | null;
  path?: string;
}) {
  let editing: string | null = null;
  const current = () => (platform === "darwin" ? owner() : null);
  const saved = (id: string) => {
    const draft = parse(readWriting(id, path));
    return typeof draft === "string" ? null : draft;
  };
  return {
    read(): WritingDraft | null {
      editing = current();
      return editing ? (saved(editing)?.draft ?? OFF) : null;
    },
    save(raw: unknown): string | null {
      const id = current();
      if (!id || id !== editing) return "Open Voice & keys again to change dictation.";
      const draft = parse(raw);
      if (typeof draft === "string") return draft;
      try {
        writeWriting(id, draft.draft, path);
        return null;
      } catch {
        return "Atlas couldn't save your changes. Try again.";
      }
    },
    async forget(): Promise<void> {
      editing = null;
      if (platform === "darwin") forgetWriting(path);
    },
    polish(text: string, app: string): string {
      const id = current();
      if (!id || !app || app.length > MAX_NAME || text.length > MAX_TEXT || text.includes("`"))
        return text;
      try {
        const choices = saved(id);
        return choices?.apps.has(app.toLowerCase()) ? polished(text, choices.spellings) : text;
      } catch {
        return text;
      }
    },
  };
}

const writing = writingPreferences({
  platform: process.platform,
  owner: () => {
    const server = readConnection();
    return server?.token ? signInOf(server) : null;
  },
});
export const polishDictation = writing.polish;
export const forgetWritingPreferences = writing.forget;

export function answerWritingPreferences(): void {
  answer(writingEdge, {
    read: () => writing.read(),
    save: (_event, raw: unknown) => writing.save(raw),
    forget: () => writing.forget(),
  });
}
