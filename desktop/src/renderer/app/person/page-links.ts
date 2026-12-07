// The `[[links]]` in a Rolodex page's markdown, and where a link leads inside the app.
import type { PageLink } from "../../api/rolodex-pages";
import { PLACE_LINK } from "../../components/markdown";
import { linkName } from "../rolodex";

const WIKI_LINK = /\[\[((?:people|companies|deals|topics|groups)\/[^\]|]+?)(?:\|([^\]]+))?\]\]/g;
/** A CommonMark fence: three or more backticks or tildes, closed by as many or more. */
const FENCE = /(^|\n)(`{3,}|~{3,})[\s\S]*?(\n\2[`~]*|$)/g;

const pathOf = (target: string) => (target.endsWith(".md") ? target : `${target}.md`);

const bracketSafe = (words: string) => words.replace(/[[\]\\]/g, (c) => `\\${c}`);

/** Each `[[link]]` as a markdown link to the page's path, named by its own words, else by
 * `names`, else by its path. */
export function withPageLinks(body: string, names: ReadonlyMap<string, string>): string {
  const fences: string[] = [];
  const held = body.replace(FENCE, (fence) => `\uE000${fences.push(fence) - 1}\uE000`);
  const linked = held.replace(WIKI_LINK, (_, target: string, words: string | undefined) => {
    const path = pathOf(target.trim());
    const name = words?.trim() || names.get(path) || linkName({ path, name: null });
    if (path.startsWith("groups/")) return bracketSafe(name);
    return `[${bracketSafe(name)}](<${path}>)`;
  });
  return linked.replace(/\uE000(\d+)\uE000/g, (_, i: string) => fences[Number(i)] ?? "");
}

const TOUCH_ACCOUNT = /( · )([^\s·[\]()<>@]+@[^\s·[\]()<>]+)$/gm;

/** Each Touches line's account as plain words, since markdown would link the address. */
export const withAccountsAsWords = (markdown: string) =>
  markdown.replace(
    TOUCH_ACCOUNT,
    (_, dot: string, address: string) => `${dot}[${address}](${PLACE_LINK})`,
  );

/** Where a link leads inside the app; null for one that leaves it. */
export type LinkPlace = { page: string } | { source: string } | null;

export function placeOfLink(href: string): LinkPlace {
  if (/^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith("//")) return null;
  let path = href.split("#")[0] ?? "";
  try {
    path = decodeURI(path);
  } catch {
    return null;
  }
  path = path.replace(/^\/+/, "");
  while (path.startsWith("./") || path.startsWith("../")) path = path.replace(/^\.\.?\//, "");
  if (/^raw\/.+/.test(path)) return { source: path };
  if (/^(people|companies|deals|topics)\/[^/]+$/.test(path)) return { page: pathOf(path) };
  return null;
}

export const namesOf = (links: readonly PageLink[]): Map<string, string> =>
  new Map(links.flatMap((link) => (link.name ? [[link.path, link.name] as [string, string]] : [])));
