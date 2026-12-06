// What Sign out forgets on this computer, wherever it happens (Settings › Account, or signed out
// elsewhere): everything the user's work left here, each value stored-values.json marks
// "signOut": "forget", through its owner. What the user typed leaves this computer with them.
import { forgetPageCopy } from "../api/page-copy";
import { forgetCardDrafts } from "./card-drafts";
import { forgetFoundToday } from "./found-today";
import { forgetSetupDrafts } from "./routine-setup-drafts";
import { forgetUnsent } from "./unsent";

export async function forgetOnSignOut(): Promise<void> {
  forgetCardDrafts();
  forgetSetupDrafts();
  forgetFoundToday();
  await forgetPageCopy();
  await forgetUnsent();
}
