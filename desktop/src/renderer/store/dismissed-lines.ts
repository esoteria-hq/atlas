// The banners the user dismissed, kept on this computer; the one owner of their stored keys.
import { useEffect, useState } from "react";
import { holdKept, keep, readKept } from "./kept";

const HEALTH_DISMISSED = "atlas.health-line.put-away";
const MAC_APP_DISMISSED = "atlas.mac-app-line.put-away";
const MAIL_OFFER_DISMISSED = "atlas.home.mail-offer.not-now";
const MODEL_NUDGE_DISMISSED = "atlas.home.model-nudge.not-now";

export type ModelNudgeKind = "background" | "decision";

function readDismissedNudges(): readonly ModelNudgeKind[] {
  const raw = readKept(MODEL_NUDGE_DISMISSED);
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (each): each is ModelNudgeKind => each === "background" || each === "decision",
    );
  } catch {
    return [];
  }
}

/** Holds what this owner keeps across Sign out's emptying of the storage (store/sign-out.ts): the
 * website's Get the Mac app line. The health line's words and the mail offer's Not now were the
 * signed-in user's, and go. */
export const holdMacAppLine = () => holdKept([MAC_APP_DISMISSED]);

/** The health line the user dismissed, by its words, and `dismiss` for the × on the one showing.
 * Once nothing is wrong (`fixed`) what was dismissed is let go, so the same loss later is told
 * again. */
export function useHealthLineDismissed(fixed: boolean): {
  dismissed: string | null;
  dismiss: (words: string | null) => void;
} {
  const [dismissed, setDismissed] = useState(() => readKept(HEALTH_DISMISSED));
  if (fixed && dismissed !== null) setDismissed(null);
  useEffect(() => {
    if (fixed) keep(HEALTH_DISMISSED, null);
  }, [fixed]);
  return {
    dismissed,
    dismiss: (words) => {
      keep(HEALTH_DISMISSED, words);
      setDismissed(words);
    },
  };
}

/** Whether the website's Get the Mac app line was dismissed, and `dismiss` for its Not now. */
export function useMacAppLineDismissed(): { dismissed: boolean; dismiss: () => void } {
  const [dismissed, setDismissed] = useState(() => readKept(MAC_APP_DISMISSED) === "1");
  return {
    dismissed,
    dismiss: () => {
      setDismissed(true);
      keep(MAC_APP_DISMISSED, "1");
    },
  };
}

/** Whether Home's offer of the account the user signed in to Atlas with was put off with its Not
 * now, folding it to the single Connect email key, and `dismiss` for that Not now. */
export function useMailOfferDismissed(): { dismissed: boolean; dismiss: () => void } {
  const [dismissed, setDismissed] = useState(() => readKept(MAIL_OFFER_DISMISSED) === "1");
  return {
    dismissed,
    dismiss: () => {
      setDismissed(true);
      keep(MAIL_OFFER_DISMISSED, "1");
    },
  };
}

/** Per-capability dismissal for Home's quiet background/decision model suggestions. */
export function useModelNudgeDismissed(): {
  dismissed: ReadonlySet<ModelNudgeKind>;
  dismiss: (kind: ModelNudgeKind) => void;
} {
  const [list, setList] = useState<readonly ModelNudgeKind[]>(() => readDismissedNudges());
  return {
    dismissed: new Set(list),
    dismiss: (kind) => {
      if (list.includes(kind)) return;
      const next = [...list, kind];
      setList(next);
      keep(MODEL_NUDGE_DISMISSED, JSON.stringify(next));
    },
  };
}
