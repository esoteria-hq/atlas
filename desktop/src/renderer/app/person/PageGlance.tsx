// A Rolodex page read short first: At a glance, then the page as folded rows
// (docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md).
import { toString } from "mdast-util-to-string";
import { useState } from "react";
import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import { unified } from "unified";
import { visit } from "unist-util-visit";
import type { RolodexPage } from "../../api/rolodex-pages";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { namesOf, placeOfLink, withAccountsAsWords, withPageLinks } from "./page-links";
import { PageSection } from "./record-parts";
import { ROVING_ROW } from "../../components/use-roving-list";

type Overview = NonNullable<RolodexPage["overview"]>;
type Section = RolodexPage["sections"][number];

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
const TOUCHES_SHOWN = 3;
const SOURCE_NOTE_PATH = /^raw\/\d{4}\/\d{2}\/[a-z0-9][a-z0-9._-]*\.md$/;
const OVERVIEW_MARKDOWN = unified().use(remarkParse).use(remarkGfm);

function overviewProse(text: string): string {
  if (!text.includes("](")) return text;
  let prose = "";
  let end = 0;
  visit(OVERVIEW_MARKDOWN.parse(text), "link", (link) => {
    const place = placeOfLink(link.url);
    if (!place || !("source" in place) || !SOURCE_NOTE_PATH.test(place.source)) return;
    const start = link.position?.start.offset;
    const after = link.position?.end.offset;
    const label = toString(link, { includeHtml: false });
    if (start === undefined || after === undefined || !label.trim()) return;
    prose += text.slice(end, start) + label;
    end = after;
  });
  return prose + text.slice(end);
}

export function AtGlance({ overview }: { overview: Overview }) {
  return (
    <PageSection label="At a glance">
      <p data-content="" className="m-0 text-[15px] leading-[1.55] text-ink">
        {overviewProse(overview.who)}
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
                {overviewProse(point.text)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {overview.next && (
        <p className="m-0 text-meta text-ink">
          <span className="font-medium">Next: </span>
          <span data-content="">{overviewProse(overview.next)}</span>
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
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(page.overview ? [] : all));
  const everyOpen = all.length > 0 && all.every((id) => open.has(id));
  const toggle = (id: string) =>
    setOpen((was) => {
      const next = new Set(was);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  const label = SECTIONS_LABEL[page.entry.kind];
  if (page.sections.length === 0) {
    return (
      <PageSection label={label} aside={null}>
        <p className="m-0 text-meta text-ink-3">Atlas hasn't written this page yet.</p>
      </PageSection>
    );
  }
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

const idOf = (section: Section, sections: readonly Section[], i: number) =>
  `${sections.slice(0, i).filter((s) => s.heading === section.heading).length}:${section.heading}`;

const sectionIds = (sections: readonly Section[]) =>
  sections.map((section, i) => idOf(section, sections, i));

function firstItems(markdown: string): { shown: string; more: number } {
  const lines = markdown.split("\n");
  const starts = lines.flatMap((line, i) => (/^[-*] /.test(line) ? [i] : []));
  if (starts.length <= TOUCHES_SHOWN) return { shown: markdown, more: 0 };
  return {
    shown: lines.slice(0, starts[TOUCHES_SHOWN]).join("\n").trimEnd(),
    more: starts.length - TOUCHES_SHOWN,
  };
}
