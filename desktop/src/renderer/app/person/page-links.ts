// The links in a Rolodex page's markdown (.scratch/rolodex-wiki/spec.md, A page): `[[people/slug]]`,
// `[[companies/slug]]`, `[[deals/slug]]` and `[[topics/slug]]`, with words of their own after a bar
// (`[[people/slug|Raj]]`), become plain markdown links named by the linked page, and
// `[[groups/slug]]`, a page the app doesn't show, its words alone; and where a link leads inside
// the app: another page (people/…md, companies/…md, deals/…md, topics/…md) or a source note
// (raw/…), however the page wrote its path
// (`../raw/…`, `./people/…`). Nothing here renders.
import type { PageLink } from "../../api/rolodex-pages";
import { PLACE_LINK } from "../../components/markdown";
import { linkName } from "../rolodex";

const WIKI_LINK = /\[\[((?:people|companies|deals|topics|groups)\/[^\]|]+?)(?:\|([^\]]+))?\]\]/g;
/** Fenced code, which keeps its words as written: three or more backticks or tildes, closed by as
 * many or more. */
const FENCE = /(^|\n)(`{3,}|~{3,})[\s\S]*?(\n\2[`~]*|$)/g;

/** A page's path for a link's target: `people/raj-mehta` → `people/raj-mehta.md`. */
const pathOf = (target: string) => (target.endsWith(".md") ? target : `${target}.md`);

/** Words safe inside a markdown link's brackets. */
const bracketSafe = (words: string) => words.replace(/[[\]\\]/g, (c) => `\\${c}`);

/** The page's markdown with each `[[link]]` a markdown link to the linked page's path, named by
 * its own words, else the page's name (`names`, by path), else its path's last part as words. */
export function withPageLinks(body: string, names: ReadonlyMap<string, string>): string {
  const fences: string[] = [];
  const held = body.replace(FENCE, (fence) => `\uE000${fences.push(fence) - 1}\uE000`);
  const linked = held.replace(WIKI_LINK, (_, target: string, words: string | undefined) => {
    const path = pathOf(target.trim());
    const name = words?.trim() || names.get(path) || linkName({ path, name: null });
    // The app shows no group page, so a group's link is its words alone.
    if (path.startsWith("groups/")) return bracketSafe(name);
    return `[${bracketSafe(name)}](<${path}>)`;
  });
  return linked.replace(/\uE000(\d+)\uE000/g, (_, i: string) => fences[Number(i)] ?? "");
}

/** The account a Touches line ends with (`· dana@acme.com`, the user's own mailbox the touch came
 * through). */
const TOUCH_ACCOUNT = /( · )([^\s·[\]()<>@]+@[^\s·[\]()<>]+)$/gm;

/** A Touches section's markdown with each line's account as words: markdown would make the
 * address a link to write to the user's own mailbox. A link to a place nothing opens keeps its
 * words (`components/markdown.tsx`). */
export const withAccountsAsWords = (markdown: string) =>
  markdown.replace(
    TOUCH_ACCOUNT,
    (_, dot: string, address: string) => `${dot}[${address}](${PLACE_LINK})`,
  );

/** Where a link in a page leads inside the app; null for one that leaves it (a web address). */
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

/** The names of the pages a page links to and from, by path, for its links' words. */
export const namesOf = (links: readonly PageLink[]): Map<string, string> =>
  new Map(links.flatMap((link) => (link.name ? [[link.path, link.name] as [string, string]] : [])));
