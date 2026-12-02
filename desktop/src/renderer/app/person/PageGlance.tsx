// A Rolodex page read short first (docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md):
// "At a glance", the page's overview (who they are, where things stand marked whose move it is,
// and the next step), then the whole page as folded rows, each showing its preview and opening to
// that section's own words exactly as the page has them, never a summary (the user, 2026-11-07).
// A page without an overview yet shows every row open, so nothing is hidden behind a missing line.
import { useState } from "react";
import type { RolodexPage } from "../../api/rolodex-pages";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { namesOf, withAccountsAsWords, withPageLinks } from "./page-links";
import { PageSection } from "./record-parts";
import { ROVING_ROW } from "../../components/use-roving-list";

type Overview = NonNullable<RolodexPage["overview"]>;
type Section = RolodexPage["sections"][number];

/** What the page's sections are headed, by its kind. */
const SECTIONS_LABEL: Record<RolodexPage["entry"]["kind"], string> = {
  person: "The page",
  company: "The company",
  deal: "The deal",
  topic: "The topic",
};

const MOVE_WORDS: Record<Overview["standing"][number]["move"], string> = {
  user: "Your move",
  them: "Waiting on them",
  none: "Standing",
};
// The touches a Touches section shows before "Show all touches".
const TOUCHES_SHOWN = 3;

export function AtGlance({ overview }: { overview: Overview }) {
  return (
    <PageSection label="At a glance">
      <p data-content="" className="m-0 text-[15px] leading-[1.55] text-ink">
        {overview.who}
      </p>
      {overview.standing.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-meta">
          {overview.standing.map((point) => (
            <li key={point.text} className="flex items-baseline gap-2">
              <span
                className={
                  point.move === "user"
                    ? "shrink-0 font-medium text-ink"
                    : "shrink-0 font-medium text-ink-3"
                }
              >
                {MOVE_WORDS[point.move]}
              </span>
              <span data-content="" className={point.move === "user" ? "text-ink" : "text-ink-2"}>
                {point.text}
              </span>
            </li>
          ))}
        </ul>
      )}
      {overview.next && (
        <p className="m-0 text-meta text-ink">
          <span className="font-medium">Next: </span>
          <span data-content="">{overview.next}</span>
        </p>
      )}
    </PageSection>
  );
}

export function FoldedPage({
  page,
  follow,
}: {
  page: RolodexPage;
  follow: (href: string) => (() => void) | null;
}) {
  const names = namesOf([
    ...page.links_to,
    ...page.linked_from,
    ...page.deals.flatMap((d) => d.people),
  ]);
  const all = sectionIds(page.sections);
  // Kept while the page is written again (a new version, its overview landing): what the user
  // opened stays open.
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(page.overview ? [] : all));
  const everyOpen = all.length > 0 && all.every((id) => open.has(id));
  const toggle = (id: string) =>
    setOpen((was) => {
      const next = new Set(was);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  // R111: the sections fill the page's width, so their label is drawn, heading a line of its own
  // with the fold-all key at its end; `On this page` is the facts' bar above.
  const label = SECTIONS_LABEL[page.entry.kind];
  if (page.sections.length === 0) {
    return (
      <PageSection label={label} aside={null}>
        <p className="m-0 text-meta text-ink-3">Atlas hasn't written this page yet.</p>
      </PageSection>
    );
  }
  // One key for the whole page only when there are three sections or more (R52).
  const foldAll = all.length >= 3 && (
    <Button variant="ghost" size="sm" onClick={() => setOpen(new Set(everyOpen ? [] : all))}>
      {everyOpen ? "Fold it all" : "Show the full page"}
    </Button>
  );
  return (
    <PageSection label={label} aside={foldAll || null}>
      <ul className="m-0 flex list-none flex-col divide-y divide-hair-2 p-0">
        {page.sections.map((section, i) => (
          <Row
            key={idOf(section, page.sections, i)}
            section={section}
            open={open.has(idOf(section, page.sections, i))}
            onToggle={() => toggle(idOf(section, page.sections, i))}
            text={(markdown) => withPageLinks(markdown, names)}
            follow={follow}
          />
        ))}
      </ul>
    </PageSection>
  );
}

function Row({
  section,
  open,
  onToggle,
  text,
  follow,
}: {
  section: Section;
  open: boolean;
  onToggle: () => void;
  text: (markdown: string) => string;
  follow: (href: string) => (() => void) | null;
}) {
  const touches = section.heading.toLowerCase().startsWith("touches");
  const [allTouches, setAllTouches] = useState(false);
  const { shown, more } = touches && !allTouches ? firstItems(section.markdown) : whole(section);
  return (
    <li className="py-2.5">
      <h3 className="m-0 text-[14px] font-medium text-ink">
        {/* A fold head is a key: its focus outline hugs its chevron and words, never the column
            (R132), and it takes the outline alone, no raise. Its words are the page's (R133). */}
        <button
          type="button"
          {...ROVING_ROW}
          aria-expanded={open}
          onClick={onToggle}
          data-fold-head=""
          className="-mx-1 inline-flex w-fit max-w-full items-baseline gap-2 rounded-[6px] px-1 text-left"
        >
          <Icon name="chev" size="xs" className={open ? "shrink-0 rotate-90" : "shrink-0"} />
          <span data-content="">{section.heading}</span>
        </button>
      </h3>
      {!open && section.preview && (
        <p data-content="" className="m-0 mt-0.5 truncate pl-5 text-meta text-ink-3">
          {section.preview}
        </p>
      )}
      {open && (
        // The page's own words, as the page has them (R133: content).
        <div data-content="" className="mt-2 pl-5">
          <Markdown
            text={text(touches ? withAccountsAsWords(shown) : shown)}
            variant="document"
            follow={follow}
          />
          {more > 0 && (
            <Button variant="ghost" size="sm" onClick={() => setAllTouches(true)}>
              Show all touches ({more} more)
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

const whole = (section: Section) => ({ shown: section.markdown, more: 0 });

/** A section's id: its heading and how many sections before it share the heading, so two
 * sections with one heading open apart, and a section keeps its id when the page is written. */
const idOf = (section: Section, sections: readonly Section[], i: number) =>
  `${sections.slice(0, i).filter((s) => s.heading === section.heading).length}:${section.heading}`;

const sectionIds = (sections: readonly Section[]) =>
  sections.map((section, i) => idOf(section, sections, i));

/** The section's words up to its fourth list item, and how many items are past it. */
function firstItems(markdown: string): { shown: string; more: number } {
  const lines = markdown.split("\n");
  const starts = lines.flatMap((line, i) => (/^[-*] /.test(line) ? [i] : []));
  if (starts.length <= TOUCHES_SHOWN) return { shown: markdown, more: 0 };
  return {
    shown: lines.slice(0, starts[TOUCHES_SHOWN]).join("\n").trimEnd(),
    more: starts.length - TOUCHES_SHOWN,
  };
}
