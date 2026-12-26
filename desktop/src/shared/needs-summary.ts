// What needs the user, as the main window hands it to main: the Dock's badge, the menu bar's count
// and list, and a notification's keys.
import type { NotificationTarget } from "../contract/generated";

export type NeedsKind = "yes" | "answer" | "unblock";

interface NeedsMenuLine {
  key: string;
  kind: NeedsKind;
  /** Under Now: Atlas's work waits on it, or it is urgent. */
  now: boolean;
  title: string;
  /** Where Open takes the user: Needs you with the card open, else the work or chat. */
  open: { card: string } | { target: NotificationTarget };
}

/** An approval's outside controls retain its displayed revision; other waits only open Atlas. */
export type NeedsMenuItem = NeedsMenuLine &
  (
    | { cardId: string; contentRevision: number; yesWord: string | null }
    | { cardId: null; contentRevision: null; yesWord: null }
  );

export interface NeedsSummary {
  /** Everything that needs the user: the menu's head line. */
  count: number;
  /** What is under Now (it holds Atlas's work up, or is urgent): the Dock's badge, the menu bar's
   * count, and what rings. */
  now: number;
  /** The first few, Now first, for the menu bar. */
  items: NeedsMenuItem[];
  /** Every approval card under Now: the only cards whose notice rings (a banner and the red
   * number only for what can't wait). */
  ringing: string[];
  /** Every other approval card waiting (Today, Whenever): its notice stays in the window. */
  quiet: string[];
  /** Each card group's cards: one thing to the user, so of each group's
   * notices only the first rings. */
  together?: string[][];
}

/** A decision from outside the window, checked against the displayed card revision. */
export interface NeedsAct {
  cardId: string;
  contentRevision: number;
  verb: "approve" | "not_now";
}

export const NO_NEEDS: NeedsSummary = { count: 0, now: 0, items: [], ringing: [], quiet: [] };

export const MENU_ITEMS = 5;

export function menuTitle(title: string, most = 48): string {
  const words = title.replace(/\s+/g, " ").trim();
  return words.length > most ? `${words.slice(0, most - 1)}…` : words;
}
