// What Make can make: the one table.
import type { IconName } from "../../components/icon";
import { type Maker, saysMaker } from "./makers";

export type Ratio = "1:1" | "4:3" | "3:4" | "16:9" | "9:16";

export const RATIOS: readonly Ratio[] = ["1:1", "4:3", "3:4", "16:9", "9:16"];
/** The shape asked for; `auto` leaves it to Atlas, by what the picture is for. */
export type Shape = Ratio | "auto";
export const SHAPES: readonly Shape[] = ["auto", ...RATIOS];
export const DEFAULT_SHAPE: Shape = "auto";
/** What a shape is for, in the words a person would pick it by. */
export const SHAPE_WORDS: Readonly<Record<Shape, string>> = {
  auto: "Atlas picks",
  "1:1": "Square",
  "4:3": "Landscape",
  "3:4": "Portrait, poster",
  "16:9": "Wide, banner",
  "9:16": "Tall, story",
};

const PICTURE_WORDS =
  /\b(pictures?|images?|photos?|illustrations?|posters?|logos?|icons?|stickers?|banners?|wallpapers?|portraits?|drawings?)\b/i;

/** Words that ask for a picture, so its shape and references show without picking Picture. */
export const asksForPicture = (words: string): boolean => PICTURE_WORDS.test(words);

export type VideoRatio = "16:9" | "9:16" | "1:1";

export const VIDEO_RATIOS: readonly VideoRatio[] = ["16:9", "9:16", "1:1"];
export const DEFAULT_VIDEO_RATIO: VideoRatio = "16:9";

export type VideoDuration = "5s" | "8s" | "10s";

export const VIDEO_DURATIONS: readonly VideoDuration[] = ["5s", "8s", "10s"];
export const DEFAULT_VIDEO_DURATION: VideoDuration = "5s";

export type AudioVoice = "Narrator" | "Warm" | "Crisp" | "Conversational";

export const AUDIO_VOICES: readonly AudioVoice[] = ["Narrator", "Warm", "Crisp", "Conversational"];
export const DEFAULT_AUDIO_VOICE: AudioVoice = "Narrator";

export type PieceKind =
  "picture" | "deck" | "document" | "sheet" | "canvas" | "video" | "audio" | "other";

export const KIND_MARK: Record<PieceKind, IconName> = {
  picture: "camera",
  deck: "computer",
  document: "doc",
  sheet: "grid",
  canvas: "dashboard",
  video: "play",
  audio: "wave",
  other: "file",
};

export interface MakeKind {
  id: string;
  word: string;
  startsWith: string;
  frame: readonly [number, number];
  mark: IconName;
  coming?: boolean;
}

export interface ServedKind {
  id: string;
  word: string;
  available: boolean;
  why_not?: string | null;
  starts_with?: string | null;
}

export const SITE_ID = "site";
export const TOOL_WORD = "Tool";
export const TOOL_SKILL = "app-creation";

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
  {
    id: SITE_ID,
    word: TOOL_WORD,
    startsWith: "Build me a little tool where ",
    frame: [4, 3],
    mark: "browser",
  },
  {
    id: "video",
    word: "Video",
    startsWith: "Make a video: ",
    frame: [16, 9],
    mark: KIND_MARK.video,
  },
  {
    id: "audio",
    word: "Audio",
    startsWith: "Make audio: ",
    frame: [4, 3],
    mark: KIND_MARK.audio,
  },
];

export const KIND_KEY_CH = Math.max(...KINDS.filter((k) => !k.coming).map((k) => k.word.length));

const known = new Map(KINDS.map((kind) => [kind.id, kind]));

const unknownKind = (served: ServedKind): MakeKind => ({
  id: served.id,
  word: served.word,
  startsWith: served.starts_with ?? `Make a ${served.word.toLowerCase()}: `,
  frame: [4, 3],
  mark: KIND_MARK.other,
});

export function kindsFor(
  served: readonly ServedKind[] | null,
  pictureOffered = true,
  toolOffered = false,
): readonly MakeKind[] {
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

export function mediaKind(
  kind: MakeKind,
  videoRatio: VideoRatio,
  videoDuration: VideoDuration,
  audioVoice: AudioVoice,
): MakeKind {
  if (kind.id === "video")
    return { ...kind, startsWith: `Make a video (${videoRatio}, ${videoDuration}): ` };
  if (kind.id === "audio") return { ...kind, startsWith: `Make audio (${audioVoice} voice): ` };
  return kind;
}

/** Whether a make has a picture's shape and references to choose. The box offers them for these
 * alone, and a shape it no longer offers isn't sent. */
export const takesShape = (kind: MakeKind, words: string, files: number): boolean =>
  kind.id === "picture" || (kind.id === "any" && (asksForPicture(words) || files > 0));

export function askOf(
  kind: MakeKind,
  words: string,
  ratio: Shape = DEFAULT_SHAPE,
  maker: Maker = "auto",
): string {
  const said = words.trim();
  const shaped = kind.id === "picture" || kind.id === "any";
  const shape = shaped && ratio !== "auto" ? ` Aspect ratio ${ratio}.` : "";
  return `${kind.startsWith}${said}${shape}${shaped ? saysMaker(maker) : ""}`;
}

export function ratioFrame(ratio: Shape): readonly [number, number] {
  if (ratio === "auto") return [4, 3];
  const [w, h] = ratio.split(":").map(Number);
  return [w ?? 1, h ?? 1];
}

/** A kind by id; Anything for one this window does not know. */
export const kindById = (id: string, list: readonly MakeKind[] = KINDS): MakeKind =>
  list.find((kind) => kind.id === id) ?? known.get(id) ?? ANY;
