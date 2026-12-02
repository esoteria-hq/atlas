// The main window's right click (HIG context-menus, edit-menus): spelling suggestions and Learn
// Spelling on a misspelt word, Cut, Copy, Paste and Select All in a field, Copy on selected words,
// Copy Link on a web or mail link. Object menus (a card, a person) aren't here.
import {
  type BrowserWindow,
  type ContextMenuParams,
  clipboard,
  Menu,
  type MenuItemConstructorOptions,
} from "electron";
import { isOutsideLink } from "./links";
import { quietWhileOpen } from "./menu-quiet";

/** What a right click offers where it landed; empty when there's nothing to offer. */
export function contextMenuTemplate(
  at: Pick<
    ContextMenuParams,
    | "dictionarySuggestions"
    | "misspelledWord"
    | "isEditable"
    | "editFlags"
    | "selectionText"
    | "linkURL"
  >,
  act: { replace(word: string): void; learn(word: string): void; copyLink(url: string): void },
): MenuItemConstructorOptions[] {
  const items: MenuItemConstructorOptions[] = [];
  for (const word of at.dictionarySuggestions.slice(0, 5))
    items.push({ label: word, click: () => act.replace(word) });
  if (at.misspelledWord)
    items.push(
      { label: "Learn Spelling", click: () => act.learn(at.misspelledWord) },
      { type: "separator" },
    );
  if (at.isEditable)
    items.push(
      { role: "cut", enabled: at.editFlags.canCut },
      { role: "copy", enabled: at.editFlags.canCopy },
      { role: "paste", enabled: at.editFlags.canPaste },
      { role: "selectAll" },
    );
  else if (at.selectionText.trim()) items.push({ role: "copy" });
  if (at.linkURL && isOutsideLink(at.linkURL)) {
    if (items.length) items.push({ type: "separator" });
    items.push({ label: "Copy Link", click: () => act.copyLink(at.linkURL) });
  }
  return items;
}

export function serveContextMenu(win: BrowserWindow): void {
  win.webContents.on("context-menu", (_event, at) => {
    const items = contextMenuTemplate(at, {
      replace: (word) => win.webContents.replaceMisspelling(word),
      learn: (word) => win.webContents.session.addWordToSpellCheckerDictionary(word),
      copyLink: (url) => clipboard.writeText(url),
    });
    if (items.length) quietWhileOpen(Menu.buildFromTemplate(items)).popup({ window: win });
  });
}
