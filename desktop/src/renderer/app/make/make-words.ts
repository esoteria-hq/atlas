// Every word Make prints, in one place.
import { NEEDS_A_CLICK } from "../../../shared/heard-words";
import { plainText } from "../../../shared/plain-text";
import { SAY_WHAT_TO_CHANGE } from "../views/view-words";
import type { PieceKind } from "./kinds";

export interface MakePrompt {
  readonly label: string;
  readonly kind: string;
  readonly words: string;
}

export const MAKE_PROMPTS: readonly MakePrompt[] = [
  {
    label: "Write a 1-page brief",
    kind: "document",
    words: "a 1-page executive brief from today's meetings",
  },
  {
    label: "Make a 6-slide deck",
    kind: "deck",
    words: "a 6-slide update deck for this week",
  },
  {
    label: "Make a cash forecast sheet",
    kind: "sheet",
    words: "a 13-week cash forecast sheet",
  },
  {
    label: "Make a picture",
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
  copyPicture: "Copy",
  copiedPicture: "Copied. Paste it anywhere.",
  copyFailed: "Atlas couldn't copy this picture.",
  notChanged: "Atlas didn't change it.",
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
  ratio: "Ratio",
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
  videoRatioLabel: "Video shape",
  videoDurationLabel: "Video length",
  audioVoiceLabel: "Audio style",
  kindsLabel: "Which pieces to show",
  moreKinds: "More kinds",
  viewLabel: "Make view",
  createTab: "Create",
  libraryTab: "Library",
  librarySubtitle: "Every app, canvas, document, media item, file, and link in one place.",
  libraryLabel: "Library",
  libraryCategoriesLabel: "Library categories",
  librarySearchPlaceholder: "Find in library",
  libraryEmpty: "Nothing in the library yet.",
  libraryEmptyTab: "Nothing in this category yet.",
  libraryNoSearchMatch: "No library items match that search.",
} as const;

export const versionsWords = (count: number): string | null =>
  count > 1 ? `${count} versions` : null;

export const versionShort = (count: number): string | null => (count > 1 ? `v${count}` : null);

export const changeVersionHeading = (number: number): string => `Change version ${number}`;

/** How long a make has gone on: "just started", then whole minutes. */
export function soFar(startedAt: number, now: number): string {
  const minutes = Math.floor((now - startedAt) / 60_000);
  return minutes < 1 ? MAKE_WORDS.justStarted : `${minutes} min`;
}

/** What is changing, by the names of what was pointed at: "Changing T-shirt and field." */
export function changingLine(targets: readonly string[]): string {
  const named = [...new Set(targets.filter((one) => one !== MAKE_WORDS.thisSpot))];
  if (!named.length) return MAKE_WORDS.changing;
  const last = named.at(-1);
  return named.length === 1
    ? `Changing ${last}.`
    : `Changing ${named.slice(0, -1).join(", ")} and ${last}.`;
}

export const aboutVersion = (name: string, words: string): string => `About ${name}: ${words}`;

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
