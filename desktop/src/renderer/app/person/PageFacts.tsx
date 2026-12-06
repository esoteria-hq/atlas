// What a Rolodex page's top block holds, as compact facts in one bar above the page's markdown
// (.scratch/rolodex-wiki/spec.md, A page), folded to a line that sums them up: how to reach them
// (what they are and when last in touch are the head's), the user's labels, Left out (who asked),
// who owes what, the deals, and the pages it is tied to, each link opening that page in place.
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

/** A page's link as a quiet key that opens it. */
function PageKey({ link, onOpen }: { link: PageLink; onOpen: (path: string) => void }) {
  return <Quiet onClick={() => onOpen(link.path)}>{linkName(link)}</Quiet>;
}

/** Links one after another, a comma between. */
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

/** Who left them out of every draft, plainly. */
const LEFT_OUT = {
  them: "Left out of every draft: they asked not to be written to.",
  user: "Left out of every draft, as you said.",
} as const;

/** A website as the user reads it: northwind.example, not https://northwind.example/. */
const siteWords = (url: string) => url.replace(/^https?:\/\//i, "").replace(/\/+$/, "");

/** A company's ways to be reached: its website, and the email domains the website doesn't say. */
function companyAt(page: RolodexPage): { site: string | null; domains: string[] } {
  const site = page.website ? siteWords(page.website) : null;
  const host = site
    ?.split("/")[0]
    ?.replace(/^www\./i, "")
    .toLowerCase();
  return { site, domains: page.domains.filter((domain) => domain.toLowerCase() !== host) };
}

/** "Show N more" under a folded list, one of the page's arrow stops. Pressed, it goes, so the
 * keyboard goes to the first stop it showed, else to the stop after it. */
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

// The people Contact shows before "Show N more".
const PEOPLE_SHOWN = 5;

/** A company's people, each opening their page, with their role and first address. */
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

/** What the top block's facts are headed, by the kind of page: how to reach a person or a company;
 * a deal's or a topic's own. */
const TOP_FACTS: Record<RolodexPage["entry"]["kind"], string> = {
  person: "Contact",
  company: "Contact",
  deal: "Deal",
  topic: "Topic",
};

/** The top block's facts: a deal's company, stage, amount and close; how to reach them (a company:
 * its website, domains and people; a deal's or a topic's people, and a topic's companies), what
 * they are, last in touch, labels, Left out. */
function TopFacts({
  page,
  now,
  zone,
  onOpen,
}: {
  page: RolodexPage;
  now: number;
  /** The user's time zone, whose calendar its days are said on. */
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
    // What they are, and a person's last touch, are the head's third line's to say (R52).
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

/** A piece of the facts' bar's line; `content` when its words are the user's own data (R133). */
interface SummaryPart {
  words: string;
  content?: boolean;
}

const counted = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The facts in one line: their first address (a company's website, else its first domain, and
 * how many people work there), that they wait on the user, that they are left out, who owes how
 * many, the deals, and how many pages it is tied to; else when the page last changed. */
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

/** The page's facts as one bar under its line, folded at first (the user, 2026-11-25): its key
 * says the facts in one line and opens to all of them, side by side where there is room. */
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
          {/* Contact, first, holds an address on a line of its own where there is room. */}
          <div className="grid gap-x-7 gap-y-6 @lg:grid-cols-2 @2xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)]">
            <TopFacts page={page} now={now} zone={zone} onOpen={onOpen} />
            <Owes owes={page.owes} now={now} />
            <Deals deals={page.deals} now={now} zone={zone} onOpen={onOpen} />
            <TiedTo page={page} onOpen={onOpen} />
          </div>
        </div>
      )}
    </section>
  );
}

/** "You: send pricing, due Oct 25". */
function owedWords(owed: PageOwed, now: number): string {
  const due = owed.due ? dueWords(owed.due, now) : null;
  return `${owed.who === "user" ? "You" : "Them"}: ${owed.what}${due ? `, ${due}` : ""}`;
}

/** The open things someone owes, each with who and when. */
// The promises Who owes what shows before "Show N more": the soonest due.
const OWES_SHOWN = 3;

function Owes({ owes, now }: { owes: readonly PageOwed[]; now: number }) {
  const [all, setAll] = useState(false);
  if (owes.length === 0) return null;
  const soonest = [...owes].sort((a, b) => (a.due ?? "9999").localeCompare(b.due ?? "9999"));
  const shown = all ? soonest : soonest.slice(0, OWES_SHOWN);
  return (
    <PageSection label="Who owes what">
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-meta">
        {shown.map((owed, i) => (
          <li key={`${i}-${owed.what}`} className={owed.who === "user" ? "text-ink" : "text-ink-2"}>
            {owedWords(owed, now)}
          </li>
        ))}
      </ul>
      {shown.length < soonest.length && (
        <ShowMore more={soonest.length - shown.length} onShow={() => setAll(true)} />
      )}
    </PageSection>
  );
}

/** "Negotiating", with the CRM's word beside it when it differs. */
const stageWords = (deal: PageDeal) => {
  const stage = stageWord(deal.stage);
  return deal.crm_stage && deal.crm_stage.toLowerCase() !== deal.stage.toLowerCase()
    ? `${stage} (your CRM: ${deal.crm_stage})`
    : stage;
};

/** The deals on a company's page: stage, amount, close, and everyone on each; a deal written up
 * on a page of its own opens it from its name. */
function Deals({
  deals,
  now,
  zone,
  onOpen,
}: {
  deals: readonly PageDeal[];
  now: number;
  /** The user's time zone, whose calendar its days are said on. */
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
                // A no-break space before each dot, so a narrow column never starts a line on one.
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

/** The pages this one links to and the pages that link to it, each once; the company the head's
 * second line names (R52), and the pages the facts already link (a company's people and its
 * deals' pages, a deal's or a topic's people and companies), are not listed again. */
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

/** The pages this one is tied to, each opening in place. */
function TiedTo({ page, onOpen }: { page: RolodexPage; onOpen: (path: string) => void }) {
  const tied = tiedOf(page);
  if (tied.length === 0) return null;
  return (
    <PageSection label="Tied to">
      <p className="m-0 text-meta">
        <PageKeys links={tied} onOpen={onOpen} />
      </p>
    </PageSection>
  );
}
