// Where an answer's `#atlas/<page>[/<row>]` link leads inside the app (the engine's app map).
import { PLACE_LINK } from "../../components/markdown";
import { EVERY_PAGE, type Section } from "../shell/nav";
import { partOfRow, type SettingsTab, TABS } from "../settings";

export type Place = { section: Section; tab?: SettingsTab; anchor?: string };

const isPage = (word: string): word is Section => EVERY_PAGE.some((page) => page.section === word);
const isSettingsTab = (word: string): word is SettingsTab =>
  word === "speech" ||
  word === "audio" ||
  word === "image" ||
  word === "video" ||
  TABS.some(([tab]) => tab === word);
const isAnchor = (word: string): boolean => /^[a-z0-9]+(-[a-z0-9]+)*$/.test(word);

/** The page or Settings section an answer's link opens, and its row; null for anything else. */
export function placeOfAnswerLink(href: string): Place | null {
  if (!href.startsWith(PLACE_LINK)) return null;
  const [page = "", ...rest] = href.slice(PLACE_LINK.length).split("/");
  if (!isPage(page)) return null;
  const [tab, anchor] = page === "settings" ? rest : [undefined, ...rest];
  if (rest.length > (page === "settings" ? 2 : 1)) return null;
  if (tab !== undefined && !(page === "settings" && isSettingsTab(tab))) return null;
  if (anchor !== undefined && !isAnchor(anchor)) return null;
  return { section: page, ...(tab && { tab: partOfRow(tab, anchor) }), ...(anchor && { anchor }) };
}
