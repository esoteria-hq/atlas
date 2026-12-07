// The main window's pages, found by the build from each folder's `page.ts` under app/.
import type { ComponentType } from "react";
import { isRecord } from "../../shared/narrow";
import { lazyPage } from "./lazy-page";
import type { Section } from "./shell/nav";

export type PageView =
  | { loads: "first-chunk"; view: ComponentType }
  | { loads: "lazy"; view: () => Promise<ComponentType> };

/**
 * What a folder's `page.ts` exports as `pages`; it adds the same ids to `Places` (shell/nav.ts).
 */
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

/** Each place with the one page that draws it; throws, naming the fix, on a file with no pages, a
 * page with no view, or two files drawing one place. */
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

// One lazy component per view, so React keeps a view shared by two places going between them.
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

/** The view that draws `id`; throws for a place added to `Places` from a file not named page.ts. */
export function pageView(id: Section): ComponentType {
  const view = VIEWS.get(id);
  if (!view)
    throw new Error(
      `Nothing draws "${id}": add it to Places in the page.ts of its folder under app/, beside its view.`,
    );
  return view;
}
