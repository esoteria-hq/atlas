// The banners the user dismissed, kept on this computer (old Atlas ADR-865 and ADR-915): the health
// line's words, until that problem is fixed, the website's Get the Mac app line, and Home's offer of
// the account the user signed in with. The one owner of their keys (stored-values.json); the older
// keys keep the older builds' "put-away" so nothing needs moving.
import { useEffect, useState } from "react";
import { keep, readKept } from "./kept";

const HEALTH_DISMISSED = "atlas.health-line.put-away";
const MAC_APP_DISMISSED = "atlas.mac-app-line.put-away";
const MAIL_OFFER_DISMISSED = "atlas.home.mail-offer.not-now";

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
