// A Rolodex page's facts, in one bar above the page's markdown, folded to a line that sums them up.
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
import { Icon } from "../../components/icon";
import { inSentence } from "../../lib/time";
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

interface SummaryPart {
  words: string;
  content?: boolean;
}

const counted = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function factsSummary(page: RolodexPage, now: number, zone: string | undefined): SummaryPart[] {
  const { entry } = page;
  const owe = (who: PageOwed["who"]) => page.owes.filter((owed) => owed.who === who).length;
  const tied = tiedOf(page);
  const { site, domains } = companyAt(page);
  const reach = page.handles[0] ?? site ?? domains[0];
  const deal = entry.kind === "deal" ? entry.deal : null;
  const people = counted(page.people.length, "person", "people");
  const parts: (SummaryPart | null)[] = [
    deal ? { words: stageWord(deal.stage), content: true } : null,
    deal && deal.amount !== null
      ? { words: fmtAmount(deal.amount, deal.currency), content: true }
      : null,
    deal?.close
      ? { words: `closes ${inSentence(dayOf(deal.close, now, zone))}`, content: true }
      : null,
    reach ? { words: reach, content: true } : null,
    page.people.length > 0
      ? { words: entry.kind === "company" ? `${people} at ${entry.name}` : people }
      : null,
    entry.kind === "topic" && page.companies.length > 0
      ? { words: counted(page.companies.length, "company", "companies") }
      : null,
    entry.waiting_on_user ? { words: "They wrote last and wait on you" } : null,
    entry.left_out ? { words: "Left out of every draft" } : null,
    owe("user") > 0 ? { words: `You owe ${owe("user")}` } : null,
    owe("them") > 0 ? { words: `They owe ${owe("them")}` } : null,
    page.deals.length > 0 ? { words: counted(page.deals.length, "deal", "deals") } : null,
    tied.length > 0
      ? {
          words: tied.every((link) => link.path.startsWith("people/"))
            ? `Tied to ${counted(tied.length, "person", "people")}`
            : `Tied to ${counted(tied.length, "page", "pages")}`,
        }
      : null,
  ];
  const said = parts.filter((part): part is SummaryPart => part !== null);
  return said.length > 0
    ? said
    : [{ words: `Page updated ${inSentence(dayOf(entry.updated, now, zone))}` }];
}

export function FactsBar({
  page,
  now,
  onOpen,
}: {
  page: RolodexPage;
  now: number;
  onOpen: (path: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const zone = useRepZone();
  return (
    <section aria-label="On this page" className="rounded-[10px] shadow-line">
      <button
        type="button"
        {...ROVING_ROW}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full min-w-0 items-center gap-3 rounded-[10px] px-4 py-3 text-left text-meta"
      >
        <Icon name="chev" size="xs" className={open ? "shrink-0 rotate-90" : "shrink-0"} />
        <span className="flex-none font-medium text-ink">On this page</span>
        <span className="min-w-0 flex-1 truncate text-ink-3">
          {factsSummary(page, now, zone).map((part, i) => (
            <Fragment key={part.words}>
              {i > 0 && " · "}
              {part.content ? <span data-content="">{part.words}</span> : part.words}
            </Fragment>
          ))}
        </span>
        <span className="flex-none text-ink-3">{open ? "Hide" : "Show"}</span>
      </button>
      {open && (
        <div className="@container border-t border-hair-2 px-4 pt-4 pb-5">
          <div className="grid gap-x-7 gap-y-6 @lg:grid-cols-2 @2xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)]">
            <TopFacts page={page} now={now} zone={zone} onOpen={onOpen} />
            <Owes owes={page.owes} now={now} zone={zone} />
            <Deals deals={page.deals} now={now} zone={zone} onOpen={onOpen} />
            <TiedTo page={page} onOpen={onOpen} />
          </div>
        </div>
      )}
    </section>
  );
}

function owedWords(owed: PageOwed, now: number, zone: string | undefined): string {
  const due = owed.due ? dueWords(owed.due, now, zone) : null;
  return `${owed.who === "user" ? "You" : "Them"}: ${owed.what}${due ? `, ${due}` : ""}`;
}

const OWES_SHOWN = 3;

function Owes({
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
