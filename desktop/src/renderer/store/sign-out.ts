// What signing out forgets on this computer. A key refused from elsewhere (another computer's Sign
// out, or `atlas setup` replacing the key) forgets only what the user typed here
// (`forgetTyped`). A Sign out the user pressed on this computer forgets that, then main empties the
// browser's storage and the rest it keeps (window.atlas.signIn.forget), and the owners of this
// computer's own settings, each value stored-values.json marks "signOut": "keep", put theirs back
// (`forgetOnSignOut`;
// docs/adr/2026-12-07-ending-the-engines-token-closes-the-sockets-it-opened.md).
import { atom } from "nanostores";
import { NOT_FORGOTTEN, type NotForgotten } from "../../preload/bridge";
import { forgetPageCopy } from "../api/page-copy";
import { forgetAsked } from "./asked";
import { forgetCardDrafts } from "./card-drafts";
import { holdCodeShortcuts } from "./code-shortcuts";
import { holdComposerPrefs } from "./composer-prefs";
import { forgetFoundToday } from "./found-today";
import { holdMacAppLine } from "./dismissed-lines";
import { holdGreeted } from "./home-greeted";
import { forgetOfflineQueue } from "./offline-queue";
import { forgetMe } from "./me";
import { clearPinnedChats } from "./pinned-chats";
import { resetSyncState } from "./sync-state";
import { holdRailFold } from "./rail-fold";
import { forgetSetupDrafts } from "./routine-setup-drafts";
import { holdSidePaneWidth } from "./side-pane";
import { holdTaught } from "./taught";
import { holdTheme } from "./theme";
import { forgetUnsent } from "./unsent";
import { holdUpdateCard } from "./update-card";

/** From a Sign out pressed here until Atlas reopens: Signed out holds Sign in on this computer
 * meanwhile, so a restart can't cut the forgetting short. */
export const $signingOut = atom(false);

const SETTINGS = [
  holdRailFold,
  holdSidePaneWidth,
  holdComposerPrefs,
  holdCodeShortcuts,
  holdUpdateCard,
  holdGreeted,
  holdTaught,
  holdMacAppLine,
  holdTheme,
];

/** What the user typed here: card and routine drafts, Found today, the page copy, unsent chats. */
export async function forgetTyped(): Promise<void> {
  forgetCardDrafts();
  forgetSetupDrafts();
  forgetFoundToday();
  forgetAsked();
  forgetOfflineQueue();
  clearPinnedChats();
  forgetMe();
  resetSyncState();
  if (!$signingOut.get() && window.atlas?.platform === "darwin") {
    await window.atlas.writing
      ?.forget()
      .catch(() => console.warn("[sign-out] couldn't erase dictation settings"));
  }
  await forgetPageCopy();
  await forgetUnsent();
}

/** What a Sign out pressed here couldn't delete from this computer, until a try deletes it all:
 * Signed out says it, with Try deleting again. */
export const $notForgotten = atom<readonly NotForgotten[]>([]);

/** Sign out pressed on this computer; resolves with what this computer still keeps of the user,
 * every part when main couldn't say. Main's part runs, and the settings come back, even when
 * forgetting what was typed fails: the browser storage main empties holds it. */
export async function forgetOnSignOut(): Promise<readonly NotForgotten[]> {
  const putBack = SETTINGS.map((hold) => hold());
  try {
    await forgetTyped().catch((error: unknown) =>
      console.warn(`[sign-out] forgetting what was typed here failed: ${String(error)}`),
    );
    return await window.atlas.signIn.forget().catch((error: unknown) => {
      console.warn(`[sign-out] forgetting what this computer kept failed: ${String(error)}`);
      return NOT_FORGOTTEN.filter(
        (part) =>
          part !== "dictation settings" ||
          (window.atlas.platform === "darwin" && window.atlas.writing),
      );
    });
  } finally {
    for (const back of putBack) back();
  }
}
