// What signing out forgets on this computer. A key refused from elsewhere (another computer's Sign
// out, or `atlas setup` replacing the key) forgets only what the user typed here
// (`forgetTyped`). A Sign out the user pressed on this computer forgets that, then main empties the
// browser's storage and the rest it keeps (window.atlas.signIn.forget), and the owners of this
// computer's own settings, each value stored-values.json marks "signOut": "keep", put theirs back
// (`forgetOnSignOut`;
// docs/adr/2026-12-07-ending-the-engines-token-closes-the-sockets-it-opened.md).
import { atom } from "nanostores";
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

/** From a Sign out pressed here until Atlas reopens: Signed out holds Sign in on this computer
 * meanwhile, so a restart can't cut the forgetting short. */
export const $signingOut = atom(false);

const SETTINGS = [
  holdRailFold,
  holdSidePaneWidth,
  holdUpdateCard,
  holdGreeted,
  holdTaught,
  holdMacAppLine,
];

/** What the user typed here: card and routine drafts, Found today, the page copy, unsent chats. */
export async function forgetTyped(): Promise<void> {
  forgetCardDrafts();
  forgetSetupDrafts();
  forgetFoundToday();
  await forgetPageCopy();
  await forgetUnsent();
}

/** Sign out pressed on this computer. Main's part runs, and the settings come back, even when
 * forgetting what was typed fails. */
export async function forgetOnSignOut(): Promise<void> {
  const putBack = SETTINGS.map((hold) => hold());
  try {
    await forgetTyped();
  } finally {
    try {
      await window.atlas.signIn.forget();
    } finally {
      for (const back of putBack) back();
    }
  }
}
