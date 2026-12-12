import type {
  CreatableKind,
  ListTab,
  PageLink,
  Relationship,
  RolodexCreateParams,
  RolodexPageEntry,
  PageDeal,
  OpenDeal,
} from "../../../desktop/src/contract/generated";

export const tabs: Record<ListTab, string> = {
  all: "Everyone",
  owed: "You owe",
  cold: "Going cold",
  companies: "Companies",
  deals: "Deals",
  topics: "Topics",
  clients: "Clients",
  prospects: "Prospects",
  partners: "Partners",
  investors: "Investors",
  advisors: "Advisors",
  vendors: "Vendors",
  colleagues: "Colleagues",
  not_sure_yet: "Not sure yet",
  no_reply_yet: "No reply yet",
  pitches: "Pitches",
  personal: "Personal",
  pipeline: "Pipeline",
  waiting: "Waiting",
};

export function nameOf({ path, name }: PageLink) {
  return (
    name ||
    (path.split("/").pop() || path)
      .replace(/\.md$/, "")
      .split("-")
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
      .join(" ")
  );
}

export function introduction(page: PageLink, via: PageLink) {
  return (
    "Draft a note to " +
    nameOf(via) +
    " only, asking for an introduction to " +
    nameOf(page) +
    ". Include a short paragraph they can forward. Do not send anything. Rolodex pages: " +
    via.path +
    " and " +
    page.path +
    "."
  );
}

type Identity = Pick<RolodexPageEntry, "kind" | "path">;
export function candidates<T extends Identity>(keep: Identity, pool: T[]) {
  return pool.filter(
    (item) => item.kind === keep.kind && item.path !== keep.path,
  );
}

export const empty = {
  name: "",
  contact: "",
  title: "",
  company: "",
  website: "",
  industry: "",
  notes: "",
};
export function createFields(
  kind: CreatableKind,
  values: typeof empty,
  relationship?: Relationship,
): RolodexCreateParams {
  const common = {
    name: values.name.trim(),
    relationship: relationship ?? null,
    notes: values.notes.trim() || null,
  };
  const items = values.contact
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  return kind === "person"
    ? {
        ...common,
        kind,
        handles: items,
        title: values.title.trim() || null,
        company: values.company.trim() || null,
      }
    : {
        ...common,
        kind,
        domains: items,
        website: values.website.trim() || null,
        industry: values.industry.trim() || null,
      };
}

export function dealLine(deal: PageDeal | OpenDeal) {
  let price = "";
  if (deal.amount !== null) {
    try {
      price = deal.amount.toLocaleString(
        undefined,
        deal.currency
          ? {
              style: "currency",
              currency: deal.currency,
              minimumFractionDigits: 0,
            }
          : {},
      );
    } catch {
      price = [deal.amount, deal.currency].join(" ");
    }
  }
  const status = ("crm_stage" in deal && deal.crm_stage) || deal.stage;
  return [price, status, deal.close].filter(Boolean).join(" · ");
}

export function recordPath(href: string) {
  let path: string;
  try {
    path = decodeURIComponent(href.split("#")[0]).replace(/^(?:\.\.?\/)+/, "");
  } catch {
    return;
  }
  if (
    path.startsWith("//") ||
    path.includes("\\") ||
    path.split("/").some((part) => part === ".." || part === ".")
  )
    return;
  path = path.replace(/^\//, "");
  if (/^raw\/.+/.test(path)) return path;
  if (/^(people|companies|deals|topics)\/[^/]+$/.test(path))
    return path.endsWith(".md") ? path : path + ".md";
}

type Segment = { text: string; path?: string };
export function segments(
  markdown: string,
  names = new Map<string, string>(),
): Segment[] {
  const parts: Segment[] = [];
  const links =
    /\[\[([^\]|]+)(?:\|([^\]]+))?\]\]|\[([^\]]+)\]\(<?([^)>]+)>?\)/g;
  let offset = 0;
  for (const match of markdown.matchAll(links)) {
    const [whole, target, alias, caption, href] = match;
    if (match.index > offset)
      parts.push({ text: markdown.slice(offset, match.index) });
    const path = recordPath((target || href).trim());
    parts.push(
      path
        ? {
            text:
              alias ||
              caption ||
              nameOf({ path, name: names.get(path) ?? null }),
            path,
          }
        : { text: caption || alias || whole },
    );
    offset = match.index + whole.length;
  }
  if (offset < markdown.length) parts.push({ text: markdown.slice(offset) });
  return parts;
}

export function matches(
  entry: Pick<
    RolodexPageEntry,
    "name" | "title" | "company_name" | "emails" | "labels"
  >,
  words: string,
) {
  const fold = (text: string) =>
    text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const text = fold(
    [
      entry.name,
      entry.title,
      entry.company_name,
      ...entry.emails,
      ...entry.labels,
    ]
      .filter(Boolean)
      .join(" "),
  );
  return fold(words)
    .split(/\s+/)
    .every((word) => text.includes(word));
}
