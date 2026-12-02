// Asking Atlas about the page the rep is on (old Atlas apps/desktop/src/renderer/lib/page-ask.ts;
// old Atlas ADR-2009): the page as the answer's ground, what was asked on it before, and the
// answer with where Atlas looked. A page with a conversation of its own (a meeting's Chat tab)
// names it, so Atlas keeps what was asked there for the next visit.
import { queryOptions } from "@tanstack/react-query";
import type {
  OnScreen,
  PageSubject,
  SuggestionPickedBy,
  SuggestionPlace,
} from "../../contract/generated";
import type { IconName } from "../components/icon";
import { kept } from "./page-copy";

/** What the page shows, as the answer's ground. */
export interface PageRef {
  /** What the page is, in a word: "brief", "documents list". */
  kind: string;
  title: string;
  /** What the page shows, in order, each line once. */
  lines: readonly string[];
  /** The one thing the page is (a meeting, a Rolodex page, a document), by its id, which Atlas
   * looks up for what it knows about it; none on a list. */
  subject?: PageSubject;
  /** The conversation Atlas keeps this ask in, on a page that has one. */
  conversation?: string;
}

/** What Atlas suggests asking: the icon of what it asks about, the few words said over the window,
 * and the whole question it asks. */
export interface AskChip {
  icon: IconName;
  label: string;
  ask: string;
}

/** What Atlas suggests asking on the page, from what it shows (`page.suggest`): up to three, none
 * when nothing there earns one. */
export type SuggestAsks = (page: PageRef) => Promise<readonly AskChip[]>;

/** What the user was shown and picked of Atlas's suggestions, by where they were shown: the labels
 * a place showed in one visit (`suggestion.shown`), and the one picked there, by click or by voice
 * (`suggestion.picked`). Atlas stops offering one shown on three days and never picked. */
export interface SuggestionReports {
  shown: (place: SuggestionPlace, labels: readonly string[]) => Promise<unknown>;
  picked: (place: SuggestionPlace, chip: AskChip, how: SuggestionPickedBy) => Promise<unknown>;
}

/** Where a page's suggestions are shown: its subject when it is one thing, else its kind and title
 * (the engine's `place_of`, which reads what was ignored there by). */
export const placeOf = (page: PageRef): SuggestionPlace =>
  page.subject
    ? { kind: page.subject.kind, id: page.subject.id }
    : { kind: page.kind, id: page.title };

/** A question asked on the page before, and its answer. */
export interface AnsweredAsk {
  question: string;
  answer: string;
}

/** Where Atlas looked for an answer, besides the page. */
export type Place =
  "mail" | "calendar" | "meetings" | "rolodex" | "memory" | "files" | "messages" | "web";

export interface PageAnswer {
  /** Markdown. */
  text: string;
  /** Each place once, in the order Atlas looked. */
  looked: readonly Place[];
  /** The session Atlas keeps the page's asks in, where what it proposed answering (a routine to
   * save) waits; none where the answer keeps no session. */
  session?: string | null;
}

/** What was asked in a page's kept conversation before, oldest first. */
export type KeptConversation = (conversation: string) => Promise<readonly AnsweredAsk[]>;

/** What was asked in `conversation` before, kept (the page copy), so the page opens with it at
 * once; what the user asks there is added to it as each answer lands (`usePageAsk`). Read again as
 * the page opens, never on focus, since the page shows what its visit opened with. */
export const keptAsksQuery = (read: KeptConversation, conversation: string) =>
  queryOptions({
    queryKey: ["page-asks", conversation],
    queryFn: () => read(conversation),
    ...kept,
    refetchOnWindowFocus: false,
  });

/** Atlas's answer to a question about the page, given what was asked on it before; `onScreen`
 * goes with a question said over Atlas's window, never a typed one. */
export type AnswerAboutPage = (
  page: PageRef,
  question: string,
  before: readonly AnsweredAsk[],
  onScreen?: OnScreen,
) => Promise<PageAnswer>;
