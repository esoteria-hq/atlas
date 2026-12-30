// Every word Make prints, in one place.
import { NEEDS_A_CLICK } from "../../../shared/heard-words";
import { plainText } from "../../../shared/plain-text";
import { SAY_WHAT_TO_CHANGE } from "../views/view-words";
import type { PieceKind } from "./kinds";

export interface MakePrompt {
  readonly label: string;
  /** What its key shows beside its kind's icon. */
  readonly short: string;
  /** The words on its blank: the ask's own, never a sample of what will come. */
  readonly blank: readonly string[];
  /** A sheet's blank: its columns. */
  readonly columns?: readonly string[];
  readonly kind: PieceKind;
  readonly words: string;
}

export const MAKE_PROMPTS: readonly MakePrompt[] = [
  {
    label: "Write a 1-page brief",
    short: "1-page brief",
    blank: ["Executive brief", "From today's meetings"],
    kind: "document",
    words: "a 1-page executive brief from today's meetings",
  },
  {
    label: "Make a 6-slide deck",
    short: "6-slide deck",
    blank: ["This week's update", "6 slides"],
    kind: "deck",
    words: "a 6-slide update deck for this week",
  },
  {
    label: "Make a cash forecast sheet",
    short: "Cash forecast",
    blank: [],
    columns: ["Week", "In", "Out", "Left"],
    kind: "sheet",
    words: "a 13-week cash forecast sheet",
  },
  {
    label: "Make a picture",
    short: "Picture",
    blank: [],
    kind: "picture",
    words: "a clean visual for our announcement",
  },
];

export const PIECE_KIND_WORD: Readonly<Record<PieceKind, string>> = {
  picture: "Picture",
  deck: "Deck",
  document: "Document",
  sheet: "Sheet",
  canvas: "Canvas",
  video: "Video",
  audio: "Audio",
  other: "File",
};

export const MAKE_WORDS = {
  subtitle: "Decks, documents, sheets, pictures, videos, and audio Atlas makes for you.",
  subtitleWithTool:
    "Decks, documents, sheets, pictures, videos, audio, and tools Atlas makes for you.",
  areaFilterLabel: "Filter by work area",
  allAreas: "All areas",
  placeholder: "Say what to make",
  startFrom: "Start from",
  placeholderOffline: "Atlas can't make anything until it's back.",
  placeholderChange: SAY_WHAT_TO_CHANGE,
  addReferences: "Add reference pictures",
  coming: "Coming",
  empty: "Say what to make and it appears here.",
  readFailed: "what it made",
  couldNotMake: "Atlas couldn't make this.",
  openChat: "Open the chat",
  tryAgain: "Try again",
  dismiss: "Dismiss",
  spaceNearlyFull: "Atlas's file space is nearly full.",
  manage: "Manage",
  today: "Today",
  earlier: "Earlier",
  pinned: "Pinned",
  pinItem: "Pin item",
  unpinItem: "Unpin item",
  versions: "Versions",
  details: "Details",
  reviseHint: "Say what to change and Atlas will save a new version.",
  justStarted: "just started",
  draftOf: (number: number) => `Draft ${number}`,
  draftAlt: "The picture so far",
  thisSpot: "This spot",
  partsLabel: "Parts of the picture",
  moreParts: "More",
  changePart: (name: string) => `Change ${name}`,
  pointAtIt: "Click anything in the picture to change it, or say it below.",
  pointAtPlace: "Click where something should change, or say it below.",
  copyPicture: "Copy",
  copiedPicture: "Copied. Paste it anywhere.",
  copyFailed: "Atlas couldn't copy this picture.",
  notChanged: "Atlas didn't change it.",
  notGiven: (count: number) =>
    count === 1
      ? "Atlas added this itself. Check it before it goes out:"
      : "Atlas added these itself. Check them before it goes out:",
  rightFacts: (count: number) => (count === 1 ? "It's right" : "They're right"),
  takeOut: (line: string) => `Take out “${line}”.`,
  takeOutKey: (line: string) => `Take out ${line}`,
  // The picture viewer's own words (app/files/PictureViewer.tsx).
  openingPicture: "Opening the picture",
  pictureFailed: "Atlas couldn't open this picture.",
  close: "Close",
  askedFor: "Asked for",
  askAbout: "Ask about this",
  madeBy: "Made by Atlas from",
  madeAt: "Made",
  savedIn: "Saved in",
  madeFrom: "Made from",
  ratio: "Shape",
  download: "Download",
  saveToDrive: "Save to Drive",
  remove: "Delete",
  removeForGood: "Delete for good",
  sayIt: "and say it",
  changing: "Changing it.",
  making: "Making it.",
  downloadIt: "Download it",
  showLast: "Show me the last one",
  needsAClick: NEEDS_A_CLICK,
  galleryLabel: "What Atlas made",
  kindLabel: "What to make",
  ratioLabel: "Picture shape",
  shapeKey: "Shape",
  makerLabel: "Who makes it",
  videoRatioLabel: "Video shape",
  videoDurationLabel: "Video length",
  audioVoiceLabel: "Audio style",
  kindsLabel: "Which pieces to show",
  moreKinds: "More kinds",
  library: "Library",
  recent: "Recent",
  from: "From",
  itsChat: "The chat it was made in",
  all: (count: number) => `All ${count}`,
} as const;

export const versionsWords = (count: number): string | null =>
  count > 1 ? `${count} versions` : null;

export const versionShort = (count: number): string | null => (count > 1 ? `v${count}` : null);

export const changeVersionHeading = (number: number): string => `Change version ${number}`;

/** What a tile says while Atlas works: "Making a deck", or "Making it" for a kind not yet known. */
export const makingLine = (word: string | null): string =>
  word ? `Making ${/^[aeiou]/i.test(word) ? "an" : "a"} ${word.toLowerCase()}` : "Making it";

/** How often `soFar` is said anew: often enough that it never lags by much. */
export const SO_FAR_EVERY_MS = 2_000;

/** How long it has gone on: "just started", then tens of seconds, then whole minutes. */
export function soFar(startedAt: number, now: number): string {
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000));
  if (seconds < 10) return MAKE_WORDS.justStarted;
  return seconds < 60 ? `${Math.floor(seconds / 10) * 10} s` : `${Math.floor(seconds / 60)} min`;
}

/** What is changing, by the names of what was pointed at: "Changing T-shirt and field". */
export function changingLine(targets: readonly string[]): string {
  const named = [...new Set(targets.filter((one) => one !== MAKE_WORDS.thisSpot))];
  if (!named.length) return "Changing it";
  const last = named.at(-1);
  return named.length === 1
    ? `Changing ${last}`
    : `Changing ${named.slice(0, -1).join(", ")} and ${last}`;
}

/** Words about an older version, by its name, or by its number when every version has one name. */
export const aboutVersion = (name: string, words: string, number?: number): string =>
  number ? `About version ${number} (${name}): ${words}` : `About ${name}: ${words}`;

export const comingName = (word: string): string => `${word}, coming`;

const LIST_MARK = /^\s*(?:\d{1,3}[.)]|[-*+])\s+/gm;
const INLINE_LIST_MARK = /:\s+\d{1,3}[.)]\s+/g;
const SENTENCE_END = /[.!?](?=\s|$)/;

export function firstSentence(said: string, most = 90): string {
  const flat = plainText(said)
    .replace(LIST_MARK, "")
    .replace(INLINE_LIST_MARK, ": ")
    .replace(/\s+/g, " ")
    .trim();
  const end = flat.search(SENTENCE_END);
  const sentence = end >= 0 ? flat.slice(0, end + 1) : flat;
  if (sentence.length <= most) return sentence;
  const cut = sentence.slice(0, most - 1);
  const space = cut.lastIndexOf(" ");
  return `${(space > 0 ? cut.slice(0, space) : cut).replace(/[\s,;:.]+$/, "")}…`;
}
