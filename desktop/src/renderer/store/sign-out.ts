// What Sign out forgets on this computer, wherever it happens (Settings › Account, or signed out
// elsewhere), in one place: each owner lets go of what it holds of the user's work, then main
// empties the browser's storage and the rest it keeps (window.atlas.signIn.forget), and the owners
// of this computer's own settings, each value stored-values.json marks "signOut": "keep", put
// theirs back. What the user typed, and every id and key of theirs, leaves this computer with them.
import { forgetPageCopy } from "../api/page-copy";
import { forgetCardDrafts } from "./card-drafts";
import { forgetFoundToday } from "./found-today";
import { holdMacAppLine } from "./dismissed-lines";
import { holdGreeted } from "./home-greeted";
import { holdRailFold } from "./rail-fold";
import { forgetSetupDrafts } from "./routine-setup-drafts";
import { holdSidePaneWidth } from "./side-pane";
import { holdTaught } from "./taught";
import { forgetUnsent } from "./unsent";
import { holdUpdateCard } from "./update-card";

const SETTINGS = [
  holdRailFold,
  holdSidePaneWidth,
  holdUpdateCard,
  holdGreeted,
  holdTaught,
  holdMacAppLine,
];

let forgetting: Promise<void> | null = null;

/** Asked again while it runs (both ways of signing out can ask at once), the same run answers. */
export function forgetOnSignOut(): Promise<void> {
  forgetting ??= forgetHere().finally(() => {
    forgetting = null;
  });
  return forgetting;
}

async function forgetHere(): Promise<void> {
  forgetCardDrafts();
  forgetSetupDrafts();
  forgetFoundToday();
  await forgetPageCopy();
  await forgetUnsent();
  const putBack = SETTINGS.map((hold) => hold());
  try {
    await window.atlas.signIn.forget();
  } finally {
    for (const back of putBack) back();
  }
}
