// The main window's pages, found by the build: a folder under app/ with a `page.ts` names the
// places it draws, each with its view and how it loads, and adds them to `Places` (shell/nav.ts).
// Vite collects those files, so a new page adds its folder's file and edits no shared list. tsc
// fails an id on one side only and a place that isn't a page; the UI map test fails a place given
// another id's page; the window checks the files as it loads, a mistake failing with words that
// name the fix.
import type { ComponentType } from "react";
import { isRecord } from "../../shared/narrow";
import { lazyPage } from "./lazy-page";
import type { Section } from "./shell/nav";

/** How a page loads: `first-chunk` with the window, its view imported by its `page.ts` (Home, Needs
 * you, the session and the takeovers); `lazy` when first wanted, or while the window is idle after
 * its first frame (`lazy-page.ts`), its view a dynamic import. */
export type PageView =
  | { loads: "first-chunk"; view: ComponentType }
  | { loads: "lazy"; view: () => Promise<ComponentType> };

/** What a folder's `page.ts` exports as `pages`: each place it draws, by its id, with its view. The
 * file adds the same ids to `Places`, so tsc rejects an id on one side only (and, by `Places`'s
 * index, a place that isn't a `PageView`). */
export type PageFile = Partial<Record<Section, PageView>>;

const VIEW_SHAPE =
  '`{ loads: "first-chunk", view: Component }` or `{ loads: "lazy", view: () => import(…) }`';

function isPageView(value: unknown): value is PageView {
  return (
    isRecord(value) &&
    (value.loads === "first-chunk" || value.loads === "lazy") &&
    typeof value.view === "function"
  );
}

/** Each place with the one page that draws it, from the `page.ts` files Vite found (by their path
 * from app/), in the files' order. Throws, naming the fix, when a file exports no pages, a page has
 * no view, or two files draw one place. */
export function readPageFiles(
  files: Readonly<Record<string, unknown>>,
): ReadonlyMap<string, PageView> {
  const pages = new Map<string, { page: PageView; file: string }>();
  for (const [path, module] of Object.entries(files)) {
    const file = `app/${path.replace(/^\.\//, "")}`;
    const declared = isRecord(module) ? module.pages : undefined;
    if (!isRecord(declared))
      throw new Error(
        `${file} exports no \`pages\`: export \`pages\`, each page's id to its view and how it loads (app/window-pages.ts, PageFile).`,
      );
    for (const [id, page] of Object.entries(declared)) {
      if (!isPageView(page))
        throw new Error(`${file} gives "${id}" no view: give it ${VIEW_SHAPE}.`);
      const first = pages.get(id);
      if (first)
        throw new Error(`${first.file} and ${file} both draw "${id}": keep it in one of them.`);
      pages.set(id, { page, file });
    }
  }
  return new Map([...pages].map(([id, { page }]) => [id, page]));
}

/** A lazy view shared by two places (a person and a company) is one component, so React keeps it
 * going between them as it did when one switch case drew both. */
const lazyViews = new Map<() => Promise<ComponentType>, ComponentType>();

function drawn(page: PageView): ComponentType {
  if (page.loads === "first-chunk") return page.view;
  const known = lazyViews.get(page.view);
  if (known) return known;
  const view = lazyPage(page.view);
  lazyViews.set(page.view, view);
  return view;
}

const VIEWS: ReadonlyMap<string, ComponentType> = new Map(
  [...readPageFiles(import.meta.glob<unknown>("./**/page.ts", { eager: true }))].map(
    ([id, page]) => [id, drawn(page)],
  ),
);

/** The view that draws `id`. tsc holds every place to a page, the UI map test holds each `page.ts`'s
 * places to its own `pages`, and Vite reads every `page.ts` under app/, so this throws only for a
 * place added to `Places` from a file of another name. The list of places is a type, so the lookup
 * can't be typed total. */
export function pageView(id: Section): ComponentType {
  const view = VIEWS.get(id);
  if (!view)
    throw new Error(
      `Nothing draws "${id}": add it to Places in the page.ts of its folder under app/, beside its view.`,
    );
  return view;
}
