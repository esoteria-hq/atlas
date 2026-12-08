// The windows' browser storage on this computer (Electron's default session, which every window
// uses), emptied when the user signs out: localStorage, sessionStorage, IndexedDB, Cache Storage,
// service workers, cookies, the HTTP cache, HTTP sign-ins and the words the user taught the spell
// checker. The window puts back this computer's own settings after (renderer/store/sign-out.ts).
import type { Session } from "electron";

type Emptied = Pick<
  Session,
  | "clearStorageData"
  | "clearCache"
  | "clearAuthCache"
  | "listWordsInSpellCheckerDictionary"
  | "removeWordFromSpellCheckerDictionary"
>;

export async function emptyBrowserStorage(session: Emptied): Promise<void> {
  // Every storage of every page at once: only this clear rewrites localStorage's files, which
  // otherwise keep a removed key's words on disk.
  await session.clearStorageData();
  await session.clearCache();
  await session.clearAuthCache();
  for (const word of await session.listWordsInSpellCheckerDictionary())
    session.removeWordFromSpellCheckerDictionary(word);
}
