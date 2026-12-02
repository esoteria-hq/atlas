# Main-window pages are found by the build

Each page of the main window declares itself in its folder's `page.ts` (`desktop/src/renderer/app/<folder>/page.ts`):
`export const pages = { calendar: { loads: "lazy", view: () => import("./CalendarPage")… } }`, a
first-chunk page importing its view (`loads: "first-chunk"`), and the same ids added to the
`Places` interface in `app/shell/nav.ts` by declaration merging
(`declare module "../shell/nav" { interface Places { calendar: typeof pages.calendar } }`).
`Section`, every place the window can go, is the ids in `Places`. What tsc checks: an id in
`pages` but not in `Places`, an id in `Places` named `typeof pages.<id>` with no such page, and an
id in `Places` that isn't a page at all (`pipeline: true`; `Places` has a `PageView` index, so the
error lands on that line of that file). What tsc can't check, an id in `Places` given another
id's page (`pipeline: typeof pages.rolodex`), `tests/skills/test_ui_map.py` fails, holding every
line of `Places` to `id: typeof pages.id;`. `app/window-pages.ts` collects every `page.ts` under `app/` with Vite's
`import.meta.glob` and checks them as the window loads: a file with no `pages`, a page with no
view, or two folders drawing one place throw with words naming the fix, so every renderer test
fails on the mistake. Before, `MainWindow.tsx` imported every view and switched on the section,
and `shell/nav.ts` listed every id, so two agents adding pages in parallel edited the same lines.

The rest of what a page is in the navigation stays in `app/shell/nav.ts` and `store/nav.ts`: the
rail's order, names and icons, crumbs, takeovers, and what lights which rail item. Moving those
into `page.ts` would make `shell/nav.ts` import every `page.ts`. `home/page.ts` imports
`HomeScreen`, whose imports reach `store/nav.ts`, which reads `EVERY_PAGE` from `shell/nav.ts`
while the module loads (`RETURNS_TO`). That cycle fails at startup only when `shell/nav.ts` starts
loading before `store/nav.ts`, which turns on import order nobody would see in a review. A second
file per folder holding only those facts, with no view, would have no cycle; it wasn't chosen
because most of them are relations between pages (the rail's order, which rail item a screen
lights), which spread across folders would become sort numbers and names checked only at load,
and a new page needs none of them unless it joins the rail or Search.

So a new page edits its own folder only, unless it needs one of these, each in a shared file:
- on the rail, in its account menu or in Search (⌘K): its row in `PAGES`, `ACCOUNT_MENU` or `ELSEWHERE`
  (`shell/nav.ts`), and its row in the sidebar of `atlas/ui_map.json`, or for a page not in the
  sidebar its label in the set `tests/skills/test_ui_map.py` leaves out;
- off the rail with a crumb word other than its id: `OFF_RAIL`; lighting a rail item:
  `RAIL_PARENT`; a takeover: `TAKEOVERS`; keeping its place inside: `KEEPS_ITS_PLACE` (all
  `shell/nav.ts`);
- off the rail and returned to after a reload: `RETURNS_TO` (`store/nav.ts`);
- first reads asked ahead: `app/page-reads.ts`;
- reached from a Trail link, a spoken phrase or a link in the app map: `shell/links.ts`,
  `shell/shell-phrases.ts`, `atlas/ui_map.json`.
