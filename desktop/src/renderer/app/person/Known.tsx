// What Atlas knows of whoever a page is about, a leaf for each part of it side by side on one
// lane: who they are and where it stands, what Atlas wrote under its own headings, the money open
// between them, who can introduce whom, and the pages tied to theirs. Long words run on in columns.
import { Fragment, type PointerEvent, type ReactNode, useId, useRef, useState } from "react";
import type { PageConnection, PageDeal, PageLink, RolodexPage } from "../../api/rolodex-pages";
import { Money } from "../../components/book-mark";
import { Face } from "../../components/face";
import { Icon, type IconName } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { Walk } from "../../components/walk";
import { inSentence } from "../../lib/time";
import { usePacked } from "../../lib/use-packed";
import {
  CompanyMark,
  FaceStack,
  firstNameOf,
  fmtAmount,
  initials,
  linkName,
  stageWord,
} from "../rolodex";
import { PageKey, PageKeys, ShowMore, tiedOf } from "./PageFacts";
import { dayWords } from "./line-of-days";
import { namesOf, placeOfLink, withAccountsAsWords, withPageLinks } from "./page-links";
import { isTouches } from "./touches";

/** What a page holds side by side before what is known goes on under itself. */
const PAGE_PX = 1_120;

type Overview = NonNullable<RolodexPage["overview"]>;
type PageBodySection = RolodexPage["sections"][number];
type Follow = (href: string) => (() => void) | null;

export interface IntroRequest {
  through: PageLink;
  target: PageLink;
  contextOnly?: boolean;
}

/** The pages tied to this one that nothing else on it opens. */
function tiesOf(page: RolodexPage, said: ReadonlySet<string>): PageLink[] {
  const shown = new Set(page.connections.flatMap((c) => c.via.map((v) => v.path)));
  return tiedOf(page).filter((link) => !shown.has(link.path) && !said.has(link.path));
}

/** What each page this one links to is called, for its `[[links]]`. */
export const linkNamesOf = (page: RolodexPage) =>
  namesOf([...page.links_to, ...page.linked_from, ...page.deals.flatMap((d) => d.people)]);

export function Known({
  page,
  short,
  sections,
  deals,
  owes,
  dayStart,
  zone,
  follow,
  onOpen,
  onIntro,
  onFix,
  onSource,
  bare = false,
  company = null,
}: {
  page: RolodexPage;
  short: string;
  sections: readonly PageBodySection[];
  deals: readonly PageDeal[];
  /** What the user owes already stands at now, so the overview's own next step isn't said again. */
  owes: boolean;
  dayStart: number;
  zone: string | undefined;
  follow: Follow;
  onOpen: (path: string) => void;
  onIntro: (req: IntroRequest) => void;
  /** Starts a correction of the part named, in the page's own ask box. */
  onFix: (part: string) => void;
  /** The source note a link under the pointer or the focus goes to; null as it leaves. */
  onSource: (source: string | null) => void;
  /** On a lane somebody else draws, after the timeline. */
  bare?: boolean;
  /** The page of where they work, said beside a page with little on it. */
  company?: RolodexPage | null;
}) {
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({
    fromRest: true,
    inPageOrder: true,
  });
  const row = useRef<HTMLDivElement>(null);
  usePacked(row, PAGE_PX);
  const names = linkNamesOf(page);
  const inTouch = !!page.entry.last_touch;
  const self: PageLink = { path: page.entry.path, name: page.entry.name };
  const paths = page.connections.filter((c) => c.kind === "mutual" || c.kind === "path");
  const intros = page.connections.filter((c) => c.kind === "intro" && c.via.length > 0);
  const said = new Set(deals.flatMap((deal) => (deal.page ? [deal.page] : [])));
  const tied = tiesOf(page, said);
  const unwritten = !page.overview && page.sections.length === 0;
  const sourceAt = (target: EventTarget | null) => {
    const link = target instanceof Element ? target.closest("a[href]") : null;
    const place = link ? placeOfLink(link.getAttribute("href") ?? "") : null;
    onSource(place && "source" in place ? place.source : null);
  };
  const label = `What Atlas knows about ${short}`;
  const leaves = (
    <div
      ref={ref}
      onKeyDown={onKeyDown}
      onFocus={(event) => {
        onFocus(event);
        sourceAt(event.target);
      }}
      onBlur={() => onSource(null)}
      onPointerOver={(event: PointerEvent) => sourceAt(event.target)}
      onPointerLeave={() => onSource(null)}
      className="flex min-h-0"
    >
      <div
        ref={row}
        role={bare ? "region" : undefined}
        aria-label={bare ? label : undefined}
        data-walk-stop={bare ? `About ${short}` : undefined}
        className="flex min-h-0"
      >
        <div data-packed="" className="packed">
          {page.overview && <AtGlance overview={page.overview} owes={owes} onFix={onFix} />}
          {sections.map((section, i) => (
            <Written
              key={idOf(section, sections, i)}
              section={section}
              text={(markdown) => withPageLinks(markdown, names)}
              follow={follow}
              onFix={onFix}
            />
          ))}
          {unwritten && (
            <Leaf label="Nothing written yet" bare>
              <p className="m-0 text-body text-ink-3">Atlas hasn't written this page yet.</p>
            </Leaf>
          )}
          {company && <Workplace page={company} onOpen={onOpen} />}
          {deals.map((deal) => (
            <Deal
              key={deal.name}
              deal={deal}
              page={page}
              dayStart={dayStart}
              zone={zone}
              onOpen={onOpen}
            />
          ))}
          {paths.length > 0 && (
            <Leaf
              label={inTouch ? "How you're connected" : `Warm paths to ${short}`}
              bare={inTouch}
            >
              {paths.map((conn) => (
                <Path
                  key={`${conn.kind}:${conn.via.map((v) => v.path).join(">")}`}
                  conn={conn}
                  inTouch={inTouch}
                  target={self}
                  onOpen={onOpen}
                  onIntro={onIntro}
                />
              ))}
            </Leaf>
          )}
          {intros.length > 0 && (
            <Leaf label={inTouch ? `Who ${short} can connect you to` : `Who ${short} knows`}>
              {intros.map((conn) => {
                const target = conn.via[0];
                return (
                  target && (
                    <Someone
                      key={target.path}
                      faces={<Face name={linkName(target)} initials={initials(linkName(target))} />}
                      who={<PageKey link={target} onOpen={onOpen} />}
                      why={conn.reason}
                    >
                      {inTouch && (
                        <Button
                          variant="quiet"
                          size="sm"
                          onClick={() => onIntro({ through: self, target })}
                        >
                          Ask {short} for an intro
                        </Button>
                      )}
                    </Someone>
                  )
                );
              })}
            </Leaf>
          )}
          <People page={page} onOpen={onOpen} />
          {page.entry.kind === "topic" && page.companies.length > 0 && (
            <Leaf label="Companies">
              <Ties links={page.companies} onOpen={onOpen} />
            </Leaf>
          )}
          {tied.length > 0 && (
            <Leaf label="Also on this page">
              <Ties links={tied} onOpen={onOpen} />
            </Leaf>
          )}
        </div>
      </div>
    </div>
  );
  return bare ? leaves : <Walk label={label}>{leaves}</Walk>;
}

/** One part of what is known. What is in it runs down, then on into the next column, so the leaf
 * is as wide as it needs to be and nothing in it scrolls. */
function Leaf({
  label,
  bare = false,
  column = 288,
  onFix,
  part,
  children,
}: {
  label: string;
  /** Its words say what it is, so its name is only read aloud. */
  bare?: boolean;
  /** A column's width, in px. */
  column?: number;
  onFix?: ((part: string) => void) | undefined;
  /** What a correction calls it, where its name is only read aloud. */
  part?: string;
  children: ReactNode;
}) {
  const id = useId();
  const called = part ?? `“${label}”`;
  return (
    <section
      aria-labelledby={id}
      data-walk-item=""
      data-walk-name={label}
      className="leaf known-leaf"
      data-bare={bare || undefined}
    >
      <div className={bare ? "sr-only" : "known-name"}>
        <h2 id={id} data-content="">
          {label}
        </h2>
      </div>
      {onFix && (
        <span className="known-fix">
          <Button
            variant="faint"
            size="icon-sm"
            aria-label={`Fix ${called}`}
            title="Tell Atlas what's wrong here"
            onClick={() => onFix(called)}
          >
            <Icon name="pen" size="s" />
          </Button>
        </span>
      )}
      <div
        data-column={column}
        className="known-columns"
        style={{ width: column, columnWidth: column }}
      >
        {children}
      </div>
    </section>
  );
}

const MOVE = {
  user: { icon: "flag", light: "amber", said: "Your move: " },
  them: { icon: "clock", light: undefined, said: "Waiting on them: " },
  none: { icon: null, light: undefined, said: "" },
} as const;

/** Who they are, then where it stands. */
function AtGlance({
  overview,
  owes,
  onFix,
}: {
  overview: Overview;
  owes: boolean;
  onFix: (part: string) => void;
}) {
  return (
    <Leaf label="At a glance" bare column={360} part="the summary" onFix={onFix}>
      <p data-content="" className="m-0 mb-4 text-row leading-[1.5] text-ink">
        {overview.who}
      </p>
      {overview.standing.length > 0 && (
        <ul
          aria-label="Where it stands"
          className="m-0 flex list-none flex-col p-0 text-body leading-[1.5]"
        >
          {overview.standing.map((point) => {
            const { icon, light, said } = MOVE[point.move];
            return (
              <li key={point.text} className="mb-2.5 flex break-inside-avoid items-start gap-2.5">
                <span
                  data-light={light}
                  className="grid h-[21px] w-[18px] flex-none place-items-center kind-ink text-ink-3"
                >
                  {icon ? (
                    <Icon name={icon} size="s" solid />
                  ) : (
                    <i aria-hidden="true" className="size-1 rounded-full bg-ink-4" />
                  )}
                </span>
                <span className={point.move === "user" ? "font-medium text-ink" : "text-ink-2"}>
                  {said && <span className="sr-only">{said}</span>}
                  <span data-content="">{point.text}</span>
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {overview.next && !owes && (
        <p className="m-0 break-inside-avoid text-body leading-[1.55] text-ink">
          <span className="font-bold">Next: </span>
          <span data-content="">{overview.next}</span>
        </p>
      )}
    </Leaf>
  );
}

/** Where someone works, in what Atlas wrote of it and who else is there. */
function Workplace({ page, onOpen }: { page: RolodexPage; onOpen: (path: string) => void }) {
  const { entry, overview } = page;
  const about = overview?.who ?? page.sections[0]?.markdown;
  if (!about) return null;
  return (
    <Leaf label={`About ${entry.name}`} bare column={360}>
      <div className="mb-3 flex items-center gap-3 text-row font-medium text-ink">
        <CompanyMark name={entry.name} />
        <PageKey link={{ path: entry.path, name: entry.name }} onOpen={onOpen} />
      </div>
      <div data-content="" className="text-body leading-[1.55] text-ink-2">
        <Markdown text={withAccountsAsWords(about)} variant="document" />
      </div>
      {(overview?.standing.length ?? 0) > 0 && (
        <ul className="m-0 mt-3 list-disc pl-4 text-body leading-[1.55] text-ink-2">
          {overview?.standing.map((point) => (
            <li key={point.text} data-content="">
              {point.text}
            </li>
          ))}
        </ul>
      )}
    </Leaf>
  );
}

/** What Atlas wrote under a heading of its own. */
function Written({
  section,
  text,
  follow,
  onFix,
}: {
  section: PageBodySection;
  text: (markdown: string) => string;
  follow: Follow;
  onFix: (part: string) => void;
}) {
  const words = isTouches(section.heading)
    ? withAccountsAsWords(section.markdown)
    : section.markdown;
  return (
    <Leaf label={section.heading} onFix={onFix} column={words.length > 420 ? 340 : 288}>
      <div data-content="" className="text-body leading-[1.55] text-ink-2">
        <Markdown text={text(words)} variant="document" follow={follow} />
      </div>
    </Leaf>
  );
}

const idOf = (section: PageBodySection, sections: readonly PageBodySection[], i: number) =>
  `${sections.slice(0, i).filter((s) => s.heading === section.heading).length}:${section.heading}`;

const stageWords = (deal: PageDeal) => {
  const stage = stageWord(deal.stage);
  return deal.crm_stage && deal.crm_stage.toLowerCase() !== deal.stage.toLowerCase()
    ? `${stage} (your CRM: ${deal.crm_stage})`
    : stage;
};

/** The money open between them: the figure first, then how it stands. */
function Deal({
  deal,
  page,
  dayStart,
  zone,
  onOpen,
}: {
  deal: PageDeal;
  page: RolodexPage;
  dayStart: number;
  zone: string | undefined;
  onOpen: (path: string) => void;
}) {
  const own = deal.page === page.entry.path;
  return (
    <Leaf label={deal.name} bare column={228}>
      <div className="flex flex-col gap-1">
        {deal.amount !== null && (
          <span className="mb-1 flex items-baseline gap-1.5">
            <Money
              book="grow"
              figure={fmtAmount(deal.amount, deal.currency)}
              className="text-title"
            />
            <span className="text-meta text-ink-3">if it closes</span>
          </span>
        )}
        <span data-content="" className="text-body font-medium text-ink">
          {deal.page && !own ? (
            <PageKey link={{ path: deal.page, name: deal.name }} onOpen={onOpen} />
          ) : (
            deal.name
          )}
        </span>
        <span className="text-meta text-ink-2">{stageWords(deal)}</span>
        {deal.close && (
          <span className="text-meta text-ink-3">
            Closes {inSentence(dayWords(deal.close, dayStart, zone))}
          </span>
        )}
        {deal.people.length > 0 && page.entry.kind === "company" && (
          <span className="text-meta text-ink-3">
            With <PageKeys links={deal.people} onOpen={onOpen} />
          </span>
        )}
      </div>
    </Leaf>
  );
}

/** A person, or the way to one, and why. */
function Someone({
  faces,
  who,
  why,
  children,
}: {
  faces: ReactNode;
  who: ReactNode;
  why: string | null | undefined;
  children?: ReactNode;
}) {
  return (
    <div className="mb-4 flex break-inside-avoid items-start gap-3">
      {faces}
      <div className="flex min-w-0 flex-col gap-0.5">
        <span data-content="" className="text-body font-medium text-ink">
          {who}
        </span>
        {why && (
          <p data-content="" className="m-0 text-meta leading-[1.45] text-ink-2">
            {why}
          </p>
        )}
        {children && <div className="pt-1.5 empty:hidden">{children}</div>}
      </div>
    </div>
  );
}

function Path({
  conn,
  inTouch,
  target,
  onOpen,
  onIntro,
}: {
  conn: PageConnection;
  inTouch: boolean;
  target: PageLink;
  onOpen: (path: string) => void;
  onIntro: (req: IntroRequest) => void;
}) {
  const first = conn.via[0];
  if (!first) return null;
  const mutual = conn.kind === "mutual";
  return (
    <Someone
      faces={<FaceStack names={conn.via.map(linkName)} size="m" />}
      why={conn.reason}
      who={
        <>
          {mutual
            ? inTouch
              ? "You both know "
              : "Through "
            : inTouch
              ? "Connected via "
              : "Through "}
          {conn.via.slice(0, mutual ? 1 : undefined).map((hop, i) => (
            <Fragment key={hop.path}>
              {i > 0 && <span className="px-1 font-normal text-ink-3">→</span>}
              <PageKey link={hop} onOpen={onOpen} />
            </Fragment>
          ))}
        </>
      }
    >
      {!inTouch && (
        <Button
          variant="quiet"
          size="sm"
          onClick={() => onIntro({ through: first, target, contextOnly: !mutual })}
        >
          Ask {firstNameOf(linkName(first))} for {mutual ? "an intro" : "context"}
        </Button>
      )}
    </Someone>
  );
}

const PEOPLE_SHOWN = 9;

/** Who is at a company, on a deal or in a topic, by face. */
function People({ page, onOpen }: { page: RolodexPage; onOpen: (path: string) => void }) {
  const [all, setAll] = useState(false);
  const { people } = page;
  if (people.length === 0) return null;
  const shown = all ? people : people.slice(0, PEOPLE_SHOWN);
  return (
    <Leaf label="People" column={248}>
      <ul className="m-0 list-none p-0">
        {shown.map((person) => (
          <li
            key={person.path}
            className="mb-3 flex min-w-0 break-inside-avoid items-center gap-3 last:mb-0"
          >
            <Face name={person.name} initials={initials(person.name)} />
            <span className="flex min-w-0 flex-col text-meta leading-[1.4]">
              <span data-content="" className="font-medium">
                <PageKey link={person} onOpen={onOpen} />
              </span>
              {(person.title || person.handle) && (
                <span data-content="" className="truncate text-ink-3">
                  {[person.title, person.handle].filter(Boolean).join(" · ")}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
      {shown.length < people.length && (
        <ShowMore more={people.length - shown.length} onShow={() => setAll(true)} />
      )}
    </Leaf>
  );
}

const TIE_ICON: Readonly<Record<string, IconName>> = { deals: "tag", topics: "hash" };

/** The other pages this one names, each opened by a press anywhere on it. */
function Ties({ links, onOpen }: { links: readonly PageLink[]; onOpen: (path: string) => void }) {
  return (
    <ul className="m-0 list-none p-0">
      {links.map((link) => {
        const name = linkName(link);
        const folder = link.path.split("/")[0] ?? "";
        const icon = TIE_ICON[folder];
        return (
          <li key={link.path} className="break-inside-avoid">
            <button
              type="button"
              data-raw="row"
              {...ROVING_ROW}
              onClick={() => onOpen(link.path)}
              className="-mx-2 flex h-10 w-[calc(100%+16px)] items-center gap-2.5 rounded-[10px] px-2 text-left text-body text-ink transition-colors [@media(hover:hover)]:hover:bg-paper"
            >
              {icon ? (
                <span className="grid w-6 flex-none place-items-center text-ink-2">
                  <Icon name={icon} size="m" />
                </span>
              ) : folder === "companies" ? (
                <CompanyMark name={name} size="s" />
              ) : (
                <Face name={name} initials={initials(name)} size="s" />
              )}
              <span className="truncate">{name}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
