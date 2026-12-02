// Where a link in Atlas's answer leads inside the app: `#atlas/<page>[/<row>]` or
// `#atlas/settings/<section>[/<row>]`, as the engine's app map (`ui_map`) gives them, the row by
// its anchor. Nothing here renders.
import { PLACE_LINK } from "../../components/markdown";
import { EVERY_PAGE, type Section } from "../shell/nav";
import { type SettingsTab, TABS } from "../settings";

export type Place = { section: Section; tab?: SettingsTab; anchor?: string };

const isPage = (word: string): word is Section => EVERY_PAGE.some((page) => page.section === word);
const isSettingsTab = (word: string): word is SettingsTab => TABS.some(([tab]) => tab === word);
/** A row's anchor as the app map writes it: lower-case words joined by hyphens. */
const isAnchor = (word: string): boolean => /^[a-z0-9]+(-[a-z0-9]+)*$/.test(word);

/** The page, or Settings section, an answer's link opens, and the row it opens at; null for a
 * place the app doesn't have and for any link that isn't one to a place. */
export function placeOfAnswerLink(href: string): Place | null {
  if (!href.startsWith(PLACE_LINK)) return null;
  const [page = "", ...rest] = href.slice(PLACE_LINK.length).split("/");
  if (!isPage(page)) return null;
  const [tab, anchor] = page === "settings" ? rest : [undefined, ...rest];
  if (rest.length > (page === "settings" ? 2 : 1)) return null;
  if (tab !== undefined && !(page === "settings" && isSettingsTab(tab))) return null;
  if (anchor !== undefined && !isAnchor(anchor)) return null;
  return { section: page, ...(tab && { tab }), ...(anchor && { anchor }) };
}
