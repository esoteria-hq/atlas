// How to reach whoever a Rolodex page is about, and the pages it opens.
import { flushSync } from "react-dom";
import type { PageLink, RolodexPage } from "../../api/rolodex-pages";
import { Icon, type IconName } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { ROVING_ROW, rovingRows } from "../../components/use-roving-list";
import { Quiet } from "./record-parts";
import { linkName } from "../rolodex";

export function PageKey({ link, onOpen }: { link: PageLink; onOpen: (path: string) => void }) {
  return <Quiet onClick={() => onOpen(link.path)}>{linkName(link)}</Quiet>;
}

export function PageKeys({
  links,
  onOpen,
}: {
  links: readonly PageLink[];
  onOpen: (path: string) => void;
}) {
  return (
    <>
      {links.map((link, i) => (
        <span key={link.path}>
          {i > 0 && ", "}
          <PageKey link={link} onOpen={onOpen} />
        </span>
      ))}
    </>
  );
}

const siteWords = (url: string) => url.replace(/^https?:\/\//i, "").replace(/\/+$/, "");

function companyAt(page: RolodexPage): { site: string | null; domains: string[] } {
  const site = page.website ? siteWords(page.website) : null;
  const host = site
    ?.split("/")[0]
    ?.replace(/^www\./i, "")
    .toLowerCase();
  return { site, domains: page.domains.filter((domain) => domain.toLowerCase() !== host) };
}

function linkedInUrl(handle: string): string | null {
  const raw = handle.trim();
  if (/^linkedin:/i.test(raw)) {
    const rest = raw.replace(/^linkedin:/i, "").replace(/^\/+/, "");
    return `https://www.linkedin.com/${rest}`;
  }
  if (/^(https?:\/\/)?(www\.)?linkedin\.com\//i.test(raw)) {
    return /^https?:\/\//i.test(raw) ? raw : `https://${raw}`;
  }
  return null;
}

function copyText(value: string) {
  void navigator.clipboard?.writeText(value).then(
    () => toast(`Copied ${value}`),
    () => toast("Couldn't copy to the clipboard."),
  );
}

interface InlineItem {
  key: string;
  icon: IconName;
  label: string;
  title: string;
  run: () => void;
}

function inlineItemsOf(page: RolodexPage): InlineItem[] {
  const items: InlineItem[] = [];
  for (const handle of page.handles) {
    const li = linkedInUrl(handle);
    if (li) {
      items.push({
        key: handle,
        icon: "link",
        label: "LinkedIn",
        title: li,
        run: () => {
          window.atlas.links.open(li);
        },
      });
    } else {
      items.push({
        key: handle,
        icon: handle.includes("@") ? "mail" : /^[+\d][\d\s().-]+$/.test(handle) ? "phone" : "chat",
        label: handle,
        title: `Copy ${handle}`,
        run: () => copyText(handle),
      });
    }
  }
  const { site, domains } = companyAt(page);
  for (const domain of domains)
    items.push({
      key: `domain:${domain}`,
      icon: "mail",
      label: `@${domain}`,
      title: `Copy ${domain}`,
      run: () => copyText(domain),
    });
  if (site && page.website) {
    const url = /^https?:\/\//i.test(page.website) ? page.website : `https://${page.website}`;
    items.push({
      key: `site:${site}`,
      icon: "globe",
      label: site,
      title: url,
      run: () => {
        window.atlas.links.open(url);
      },
    });
  }
  return items;
}

/** How to reach them, under their name: an address or a number copies, a site or profile opens. */
export function InlineHandles({ page }: { page: RolodexPage }) {
  const items = inlineItemsOf(page);
  if (items.length === 0) return null;
  return (
    <span className="ml-0.5 inline-flex flex-wrap items-center gap-x-0.5">
      {items.map((item) => (
        <button
          key={item.key}
          type="button"
          data-raw="word"
          data-content=""
          title={item.title}
          onClick={item.run}
          className="group inline-flex h-7 items-center gap-1.5 rounded-[6px] px-2 text-meta text-ink-2 transition-colors hover:bg-paper hover:text-ink"
        >
          <Icon name={item.icon} size="s" className="text-ink-3" />
          {item.label}
        </button>
      ))}
    </span>
  );
}

export function ShowMore({ more, onShow }: { more: number; onShow: () => void }) {
  return (
    <Button
      variant="ghost"
      size="sm"
      {...ROVING_ROW}
      onClick={(event) => {
        const list = event.currentTarget.closest("main") ?? document.body;
        const before = rovingRows(list);
        const index = before.indexOf(event.currentTarget);
        const after = before[index + 1] ?? before[index - 1];
        flushSync(onShow);
        (rovingRows(list).find((row) => !before.includes(row)) ?? after)?.focus();
      }}
    >
      Show {more} more
    </Button>
  );
}

export function tiedOf(page: RolodexPage): PageLink[] {
  const seen = new Set<string>([
    ...(page.entry.company ? [page.entry.company] : []),
    ...page.people.map((person) => person.path),
    ...page.companies.map((company) => company.path),
    ...page.deals.flatMap((deal) => (deal.page ? [deal.page] : [])),
  ]);
  return [...page.links_to, ...page.linked_from].filter(
    (link) => link.path !== page.entry.path && !seen.has(link.path) && !!seen.add(link.path),
  );
}
