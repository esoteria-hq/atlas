// What Make can make (FIX-SPEC-R6 S11, S24; REDESIGN-R6 5.1): the one table. With engine ask 5
// (`make.kinds`, needs Vivek: V31, V36) the list is read from the engine and this table is its
// fallback; until then nothing feeds it and the table is the list.
import type { IconName } from "../../components/icon";

export type Ratio = "1:1" | "4:3" | "3:4" | "16:9" | "9:16";

/** The engine's five ratios for a picture; 1:1 by default. */
export const RATIOS: readonly Ratio[] = ["1:1", "4:3", "3:4", "16:9", "9:16"];
export const DEFAULT_RATIO: Ratio = "1:1";

/** A piece's kind as the gallery groups it. */
export type PieceKind = "picture" | "deck" | "document" | "sheet" | "canvas" | "video" | "other";

/** Each piece kind's 14 px mark on a cover (REDESIGN-R6 11: the existing glyph set, no tile). */
export const KIND_MARK: Record<PieceKind, IconName> = {
  picture: "camera",
  deck: "computer",
  document: "doc",
  sheet: "grid",
  canvas: "dashboard",
  video: "play",
  other: "file",
};

export interface MakeKind {
  id: string;
  /** The kind key's word, and the menu row's. */
  word: string;
  /** The words the ask starts with ("Make a deck: "); empty for Anything. */
  startsWith: string;
  /** The making tile's skeleton proportion, w / h; a picture's is its chosen ratio. */
  frame: readonly [number, number];
  /** Its glyph before the word in the menu: the mark its piece wears in the gallery where it has
   * one, else its own. */
  mark: IconName;
  /** Drawn in the menu, grey, `Coming`, and never chosen (ruling 2). */
  coming?: boolean;
}

/** A kind as the engine serves it from `make.kinds` (engine ask 5e; needs Vivek, V31 and V36).
 * Built against this typed shape; nothing in the product feeds it yet. */
export interface ServedKind {
  id: string;
  word: string;
  available: boolean;
  why_not?: string | null;
  starts_with?: string | null;
}

/** The kind that starts a small tool's build in a chat (C1-R2): it never makes a making tile. */
export const SITE_ID = "site";
/** Its word, one constant (N-5 condition 1; Fable named it 2026-11-14). */
export const TOOL_WORD = "Tool";
/** The skill a `site` start rests on: the kind is listed only when the profile has it, enabled,
 * with no problem (N-5 condition 2). */
export const TOOL_SKILL = "app-creation";

/** A kind whose ask is the start of a sentence the user finishes (C1-R3): its grey words. */
export const sentenceKind = (kind: Pick<MakeKind, "id">) => kind.id === SITE_ID;

export const ANY: MakeKind = {
  id: "any",
  word: "Anything",
  startsWith: "",
  frame: [16, 9],
  mark: "spark",
};
export const PICTURE: MakeKind = {
  id: "picture",
  word: "Picture",
  startsWith: "Make a picture: ",
  frame: [1, 1],
  mark: KIND_MARK.picture,
};

/** The table, in its order. Video and Audio are last and coming (ruling 2). */
export const KINDS: readonly MakeKind[] = [
  ANY,
  PICTURE,
  {
    id: "deck",
    word: "Deck",
    startsWith: "Make a deck: ",
    frame: [16, 9],
    mark: KIND_MARK.deck,
  },
  {
    id: "document",
    word: "Document",
    startsWith: "Write a document: ",
    frame: [3, 4],
    mark: KIND_MARK.document,
  },
  {
    id: "sheet",
    word: "Sheet",
    startsWith: "Make a spreadsheet: ",
    frame: [4, 3],
    mark: KIND_MARK.sheet,
  },
  {
    id: "canvas",
    word: "Canvas",
    startsWith: "Make a Canvas: ",
    frame: [4, 3],
    mark: KIND_MARK.canvas,
  },
  // FIX-SPEC-CODING-1 C1-R1, named for what is proven (RULINGS-V1-V2 N-5 condition 1): `startsWith`
  // is word for word the start of the `app-creation` case in evals/skill_picking/cases.json. The id
  // stays `site`: the word becomes `Site or app` here, alone, once a site sentence passes (V87).
  {
    id: SITE_ID,
    word: TOOL_WORD,
    startsWith: "Build me a little tool where ",
    frame: [4, 3],
    // What it makes shows on the Sites and apps shelf, whose tile wears the browser.
    mark: "browser",
  },
  {
    id: "video",
    word: "Video",
    startsWith: "Make a video: ",
    frame: [16, 9],
    mark: KIND_MARK.video,
    coming: true,
  },
  {
    id: "audio",
    word: "Audio",
    startsWith: "Make audio: ",
    frame: [4, 3],
    mark: "wave",
    coming: true,
  },
];

/** The kind key never changes width: it is as wide as the widest word it can show. */
export const KIND_KEY_CH = Math.max(...KINDS.filter((k) => !k.coming).map((k) => k.word.length));

const known = new Map(KINDS.map((kind) => [kind.id, kind]));

/** A kind the engine serves that this table does not know (S24): its own word, 4:3, started with
 * the engine's `starts_with`, else "Make a <word>: ". */
const unknownKind = (served: ServedKind): MakeKind => ({
  id: served.id,
  word: served.word,
  startsWith: served.starts_with ?? `Make a ${served.word.toLowerCase()}: `,
  frame: [4, 3],
  mark: KIND_MARK.other,
});

/** The kinds the menu lists, in order: Anything first, the ones that can be made, then the coming
 * ones under a hairline. `served` is `make.kinds` when the engine answers it (null: absent, so
 * the table stands). `pictureOffered` is S0's probe 4: false only when a read says GenerateImage
 * is not offered; with no read (today) Picture is shown and a refusal is S12's failed tile.
 * `toolOffered`: `skill.list` holds `app-creation`, enabled, with no problem; false lists no `Tool`. */
export function kindsFor(
  served: readonly ServedKind[] | null,
  pictureOffered = true,
  toolOffered = false,
): readonly MakeKind[] {
  // `Tool` only where Atlas can do it on this profile (N-5 condition 2), served or not.
  const offered = (kind: MakeKind) => kind.id !== SITE_ID || toolOffered;
  if (!served)
    return KINDS.filter((kind) => (kind.id !== "picture" || pictureOffered) && offered(kind));
  const ready: MakeKind[] = [ANY];
  const coming: MakeKind[] = [];
  for (const one of served) {
    if (one.id === "any") continue;
    const ours = known.get(one.id);
    const kind = ours ? { ...ours, coming: false } : unknownKind(one);
    if (one.available && offered(kind)) ready.push(kind);
    else if (ours?.coming) coming.push({ ...ours, coming: true });
  }
  return [...ready, ...coming];
}

/** The ask a piece starts with: the kind's opening and the words, and for a picture of any shape
 * but square, " Aspect ratio <ratio>." at the end. Anything sends the words alone. */
export function askOf(kind: MakeKind, words: string, ratio: Ratio = DEFAULT_RATIO): string {
  const said = words.trim();
  const shape = kind.id === "picture" && ratio !== DEFAULT_RATIO ? ` Aspect ratio ${ratio}.` : "";
  return `${kind.startsWith}${said}${shape}`;
}

/** A ratio as a proportion. */
export function ratioFrame(ratio: Ratio): readonly [number, number] {
  const [w, h] = ratio.split(":").map(Number);
  return [w ?? 1, h ?? 1];
}

/** The word for "Atlas is making a <word>." while a kind is made; null for Anything. */
export const makingWord = (kindId: string): string | null =>
  kindId === "any" ? null : (known.get(kindId)?.word ?? kindId);

/** A kind by id; Anything for one this window does not know. */
export const kindById = (id: string, list: readonly MakeKind[] = KINDS): MakeKind =>
  list.find((kind) => kind.id === id) ?? known.get(id) ?? ANY;
