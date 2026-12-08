// Every word Make prints, in one place.
import { NEEDS_A_CLICK } from "../../../shared/heard-words";
import { plainText } from "../../../shared/plain-text";
import { SAY_WHAT_TO_CHANGE } from "../views/view-words";

export const MAKE_WORDS = {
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
  makingSomething: "Atlas is making something.",
  spaceNearlyFull: "Atlas's file space is nearly full.",
  manage: "Manage",
  today: "Today",
  earlier: "Earlier",
  versions: "Versions",
  details: "Details",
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
  yourLook: "Your look",
  teachRow: "Teach Atlas your look",
  teach: "Teach",
  teachAgain: "Teach Atlas again",
  teachStarts: "Learn our brand from ",
  changing: "Changing it.",
  making: "Making it.",
  downloadIt: "Download it",
  showLast: "Show me the last one",
  needsAClick: NEEDS_A_CLICK,
  galleryLabel: "What Atlas made",
  kindLabel: "What to make",
  ratioLabel: "Picture shape",
  kindsLabel: "Which pieces to show",
  moreKinds: "More kinds",
} as const;

export const makingLine = (word: string | null): string =>
  word ? `Atlas is making a ${word.toLowerCase()}.` : MAKE_WORDS.makingSomething;

export const versionsWords = (count: number): string | null =>
  count > 1 ? `${count} versions` : null;

export const learnedFrom = (source: string): string => `Learned from ${source}`;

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
