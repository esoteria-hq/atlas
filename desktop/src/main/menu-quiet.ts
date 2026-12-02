// Atlas's native menus (the menu bar's, the app menus, the Dock's, a right-click's) hand the keys
// Atlas borrows from other apps (Esc, Tab) back while they are open: see GlobalKey.suspend.
import type { Menu } from "electron";
import type { GlobalKey } from "./global-key";

const borrowed: GlobalKey[] = [];
/** The menus open now: a submenu opens inside its parent, so the keys go back once for both. */
const open = new Set<Menu>();

/** The keys Atlas borrows from other apps, given back while a menu is open. */
export function borrowKeys(...keys: GlobalKey[]): void {
  borrowed.push(...keys);
}

/** `menu`, and each menu inside it, giving the borrowed keys back while it is open. */
export function quietWhileOpen(menu: Menu): Menu {
  menu.on("menu-will-show", () => {
    if (open.has(menu)) return;
    open.add(menu);
    if (open.size === 1) for (const key of borrowed) key.suspend();
  });
  menu.on("menu-will-close", () => {
    if (!open.delete(menu)) return;
    if (open.size === 0) for (const key of borrowed) key.resume();
  });
  for (const item of menu.items) if (item.submenu) quietWhileOpen(item.submenu);
  return menu;
}
