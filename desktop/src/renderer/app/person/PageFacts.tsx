// A Rolodex page's inline header handles (A1) and open Details sections.
import { Fragment, useState } from "react";
import { flushSync } from "react-dom";
import type {
  PageDeal,
  PageLink,
  PageOwed,
  PagePerson,
  RolodexPage,
} from "../../api/rolodex-pages";
import { useRepZone } from "../../api/settings";
import { inSentence } from "../../lib/time";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { ROVING_ROW, rovingRows } from "../../components/use-roving-list";
import { type Fact, Facts, PageSection, present, Quiet } from "./record-parts";
import { dayOf, dueWords, fmtAmount, linkName, stageWord } from "../rolodex";

function PageKey({ link, onOpen }: { link: PageLink; onOpen: (path: string) => void }) {
  return <Quiet onClick={() => onOpen(link.path)}>{linkName(link)}</Quiet>;
}

function PageKeys({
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

const LEFT_OUT = {
  them: "Left out of every draft: they asked not to be written to.",
  user: "Left out of every draft, as you said.",
} as const;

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
        label: "LinkedIn",
        title: li,
        run: () => {
          window.atlas.links.open(li);
        },
      });
    } else {
      items.push({
        key: handle,
        label: handle,
        title: `Copy ${handle}`,
        run: () => copyText(handle),
      });
    }
  }
  const { site } = companyAt(page);
  if (site && page.website) {
    const url = /^https?:\/\//i.test(page.website) ? page.website : `https://${page.website}`;
    items.push({
      key: `site:${site}`,
      label: site,
      title: url,
      run: () => {
        window.atlas.links.open(url);
      },
    });
  }
  return items;
}

/** A1 plain inline contact handles (email, phone, LinkedIn, website) directly under the role. */
export function InlineHandles({ page, now }: { page: RolodexPage; now: number }) {
  const zone = useRepZone();
  const deal = page.entry.kind === "deal" ? page.entry.deal : null;
  const dealLine = deal
    ? [
        stageWord(deal.stage),
        deal.amount !== null ? fmtAmount(deal.amount, deal.currency) : null,
        deal.close ? `closes ${inSentence(dayOf(deal.close, now, zone))}` : null,
      ]
        .filter(Boolean)
        .join(" · ")
    : null;
  const items = inlineItemsOf(page);
  if (!dealLine && items.length === 0) return null;
  return (
    <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-meta text-ink-3">
      {dealLine && (
        <span data-content="" className="text-ink-2">
          {dealLine}
        </span>
      )}
      {dealLine && items.length > 0 && <span aria-hidden="true">·</span>}
      {items.map((item, i) => (
        <Fragment key={item.key}>
          {i > 0 && <span aria-hidden="true">·</span>}
          <button
            type="button"
            data-raw="word"
            data-content=""
            title={item.title}
            onClick={item.run}
            className="-mx-1 rounded-[6px] px-1 py-0.5 text-ink-2 transition-colors hover:bg-paper hover:text-ink"
          >
            {item.label}
          </button>
        </Fragment>
      ))}
    </div>
  );
}

function ShowMore({ more, onShow }: { more: number; onShow: () => void }) {
  return (
    <Button
      variant="ghost"
      size="sm"
      {...ROVING_ROW}
      onClick={(event) => {
        const list = event.currentTarget.closest("main") ?? document.body;
        const before = rovingRows(list);
        const after = before[before.indexOf(event.currentTarget) + 1];
        flushSync(onShow);
        (rovingRows(list).find((row) => !before.includes(row)) ?? after)?.focus();
      }}
    >
      Show {more} more
    </Button>
  );
}

const PEOPLE_SHOWN = 5;

function People({
  people,
  onOpen,
}: {
  people: readonly PagePerson[];
  onOpen: (path: string) => void;
}) {
  const [all, setAll] = useState(false);
  const shown = all ? people : people.slice(0, PEOPLE_SHOWN);
  return (
    <span className="flex flex-col items-start gap-1">
      {shown.map((person) => (
        <span key={person.path}>
          <Quiet onClick={() => onOpen(person.path)}>{person.name}</Quiet>
          {[person.title, person.handle].map((words) => words && ` · ${words}`)}
        </span>
      ))}
      {shown.length < people.length && (
        <ShowMore more={people.length - shown.length} onShow={() => setAll(true)} />
      )}
    </span>
  );
}

const TOP_FACTS: Record<RolodexPage["entry"]["kind"], string> = {
  person: "Contact",
  company: "Contact",
  deal: "Deal",
  topic: "Topic",
};

function TopFacts({
  page,
  now,
  zone,
  onOpen,
}: {
  page: RolodexPage;
  now: number;
  zone: string | undefined;
  onOpen: (path: string) => void;
}) {
  const { entry } = page;
  const { site, domains } = companyAt(page);
  const deal = entry.kind === "deal" ? entry.deal : null;
  const facts = present([
    entry.kind === "deal" && entry.company
      ? {
          term: "Company",
          content: true,
          value: (
            <PageKey link={{ path: entry.company, name: entry.company_name }} onOpen={onOpen} />
          ),
        }
      : null,
    deal ? { term: "Stage", value: stageWords(deal), content: true } : null,
    deal && deal.amount !== null
      ? { term: "Amount", value: fmtAmount(deal.amount, deal.currency), content: true }
      : null,
    deal?.close ? { term: "Closes", value: dayOf(deal.close, now, zone), content: true } : null,
    site ? { term: "Website", value: site, content: true } : null,
    domains.length > 0 ? { term: "Email at", value: domains.join(", "), content: true } : null,
    page.people.length > 0
      ? { term: "People", content: true, value: <People people={page.people} onOpen={onOpen} /> }
      : null,
    entry.kind === "topic" && page.companies.length > 0
      ? {
          term: "Companies",
          content: true,
          value: <PageKeys links={page.companies} onOpen={onOpen} />,
        }
      : null,
    page.handles.length > 0
      ? {
          term: "Reached at",
          content: true,
          value: (
            <span className="flex flex-col">
              {page.handles.map((handle) => (
                <span key={handle}>{handle}</span>
              ))}
            </span>
          ),
        }
      : null,
    entry.waiting_on_user ? { term: "Waiting", value: "They wrote last and wait on you." } : null,
    entry.labels.length > 0
      ? { term: "Your labels", value: entry.labels.join(", "), content: true }
      : null,
    entry.left_out ? { term: "Left out", value: LEFT_OUT[entry.left_out] } : null,
    { term: "Page updated", value: dayOf(entry.updated, now, zone), content: true },
  ] satisfies (Fact | null)[]);
  return (
    <PageSection label={TOP_FACTS[entry.kind]}>
      <Facts facts={facts} />
    </PageSection>
  );
}

/** Structured contact, commitment, deal, and link sections inside Details & notes. */
export function PageDetails({
  page,
  now,
  onOpen,
}: {
  page: RolodexPage;
  now: number;
  onOpen: (path: string) => void;
}) {
  const zone = useRepZone();
  return (
    <div className="flex flex-col gap-6">
      <TopFacts page={page} now={now} zone={zone} onOpen={onOpen} />
      <Owes owes={page.owes} now={now} zone={zone} />
      <Deals deals={page.deals} now={now} zone={zone} onOpen={onOpen} />
      <TiedTo page={page} onOpen={onOpen} />
    </div>
  );
}

function owedWords(owed: PageOwed, now: number, zone: string | undefined): string {
  const due = owed.due ? dueWords(owed.due, now, zone) : null;
  return `${owed.who === "user" ? "You" : "Them"}: ${owed.what}${due ? `, ${due}` : ""}`;
}

const OWES_SHOWN = 3;

export function Owes({
  owes,
  now,
  zone,
}: {
  owes: readonly PageOwed[];
  now: number;
  zone: string | undefined;
}) {
  const [all, setAll] = useState(false);
  if (owes.length === 0) return null;
  const soonest = [...owes].sort((a, b) => (a.due ?? "9999").localeCompare(b.due ?? "9999"));
  const shown = all ? soonest : soonest.slice(0, OWES_SHOWN);
  return (
    <PageSection label="Who owes what">
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-meta">
        {shown.map((owed, i) => (
          <li key={`${i}-${owed.what}`} className={owed.who === "user" ? "text-ink" : "text-ink-2"}>
            {owedWords(owed, now, zone)}
          </li>
        ))}
      </ul>
      {shown.length < soonest.length && (
        <ShowMore more={soonest.length - shown.length} onShow={() => setAll(true)} />
      )}
    </PageSection>
  );
}

const stageWords = (deal: PageDeal) => {
  const stage = stageWord(deal.stage);
  return deal.crm_stage && deal.crm_stage.toLowerCase() !== deal.stage.toLowerCase()
    ? `${stage} (your CRM: ${deal.crm_stage})`
    : stage;
};

function Deals({
  deals,
  now,
  zone,
  onOpen,
}: {
  deals: readonly PageDeal[];
  now: number;
  zone: string | undefined;
  onOpen: (path: string) => void;
}) {
  if (deals.length === 0) return null;
  return (
    <PageSection label={deals.length > 1 ? "Deals" : "Deal"}>
      <ul className="m-0 flex list-none flex-col gap-3 p-0 text-meta">
        {deals.map((deal) => (
          <li key={deal.name} className="flex flex-col gap-0.5">
            <b className="font-medium text-ink">
              {deal.page ? (
                <PageKey link={{ path: deal.page, name: deal.name }} onOpen={onOpen} />
              ) : (
                deal.name
              )}
            </b>
            <span className="text-ink-2">
              {[
                stageWords(deal),
                deal.amount !== null ? fmtAmount(deal.amount, deal.currency) : null,
                deal.close ? `closes ${inSentence(dayOf(deal.close, now, zone))}` : null,
              ]
                .filter(Boolean)
                .join("\u00a0· ")}
            </span>
            {deal.people.length > 0 && (
              <span className="text-ink-3">
                With <PageKeys links={deal.people} onOpen={onOpen} />
              </span>
            )}
          </li>
        ))}
      </ul>
    </PageSection>
  );
}

function tiedOf(page: RolodexPage): PageLink[] {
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

function TiedTo({ page, onOpen }: { page: RolodexPage; onOpen: (path: string) => void }) {
  const tied = tiedOf(page);
  if (tied.length === 0) return null;
  return (
    <PageSection label="Tied to">
      <p className="m-0 text-meta">
        {tied.map((link, i) => {
          const name = linkName(link);
          const hasComma = i < tied.length - 1;
          return (
            <Fragment key={link.path}>
              <button
                type="button"
                {...ROVING_ROW}
                aria-label={name}
                onClick={() => onOpen(link.path)}
                className="pointer-events-none text-ink-2 [overflow-wrap:anywhere]"
              >
                <span className="pointer-events-auto underline decoration-hair underline-offset-[3px] [@media(hover:hover)]:hover:text-ink">
                  {name}
                </span>
                {hasComma && (
                  <span aria-hidden="true" className="text-ink">
                    ,
                  </span>
                )}
              </button>
              {hasComma && " "}
            </Fragment>
          );
        })}
      </p>
    </PageSection>
  );
}
