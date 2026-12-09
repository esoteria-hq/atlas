// A Rolodex page's At a glance overview and open editorial sections (Option A1).
import { useState } from "react";
import type { RolodexPage } from "../../api/rolodex-pages";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { namesOf, withAccountsAsWords, withPageLinks } from "./page-links";
import { PageSection } from "./record-parts";

type Overview = NonNullable<RolodexPage["overview"]>;
export type PageBodySection = RolodexPage["sections"][number];

const TOUCHES_SHOWN = 3;

export function isHistorySection(heading: string): boolean {
  const lower = heading.trim().toLowerCase();
  return (
    lower.startsWith("touches") ||
    lower.startsWith("what happened") ||
    lower.startsWith("history") ||
    lower.startsWith("timeline") ||
    lower.startsWith("meetings")
  );
}

export function AtGlance({ overview }: { overview: Overview }) {
  const userMoves = overview.standing.filter((point) => point.move === "user");
  const theirMoves = overview.standing.filter((point) => point.move === "them");
  const standingNotes = overview.standing.filter((point) => point.move === "none");
  return (
    <div className="flex flex-col gap-5">
      <PageSection label="At a glance">
        <p data-content="" className="m-0 text-[15px] leading-[1.6] text-ink">
          {overview.who}
        </p>
      </PageSection>
      {userMoves.length > 0 && (
        <section
          aria-label="Your move"
          className="flex flex-col gap-1.5 rounded-[10px] bg-paper px-4 py-3"
        >
          <h3 className="m-0 text-meta font-semibold text-ink">Your move</h3>
          {userMoves.map((point) => (
            <p key={point.text} data-content="" className="m-0 text-body leading-[1.55] text-ink">
              {point.text}
            </p>
          ))}
        </section>
      )}
      {theirMoves.length > 0 && (
        <section
          aria-label="Waiting on them"
          className="flex flex-col gap-1.5 rounded-[10px] bg-paper px-4 py-3"
        >
          <h3 className="m-0 text-meta font-semibold text-ink">Waiting on them</h3>
          {theirMoves.map((point) => (
            <p key={point.text} data-content="" className="m-0 text-body leading-[1.55] text-ink-2">
              {point.text}
            </p>
          ))}
        </section>
      )}
      {standingNotes.length > 0 && (
        <PageSection label="Where it stands">
          <ul className="m-0 flex flex-col gap-1.5 pl-4 text-body leading-[1.55] text-ink-2">
            {standingNotes.map((point) => (
              <li key={point.text} data-content="">
                {point.text}
              </li>
            ))}
          </ul>
        </PageSection>
      )}
      {overview.next && (
        <p className="m-0 text-body leading-[1.55] text-ink">
          <span className="font-semibold">Next: </span>
          <span data-content="">{overview.next}</span>
        </p>
      )}
    </div>
  );
}

export function OpenSections({
  page,
  sections,
  follow,
}: {
  page: RolodexPage;
  sections: readonly PageBodySection[];
  follow: (href: string) => (() => void) | null;
}) {
  const names = namesOf([
    ...page.links_to,
    ...page.linked_from,
    ...page.deals.flatMap((d) => d.people),
  ]);
  if (sections.length === 0) return null;
  return (
    <div className="flex flex-col divide-y divide-hair-2">
      {sections.map((section, i) => (
        <OpenSection
          key={idOf(section, sections, i)}
          section={section}
          text={(markdown) => withPageLinks(markdown, names)}
          follow={follow}
        />
      ))}
    </div>
  );
}

function OpenSection({
  section,
  text,
  follow,
}: {
  section: PageBodySection;
  text: (markdown: string) => string;
  follow: (href: string) => (() => void) | null;
}) {
  const touches = section.heading.toLowerCase().startsWith("touches");
  const [allTouches, setAllTouches] = useState(false);
  const { shown, more } = touches && !allTouches ? firstItems(section.markdown) : whole(section);
  return (
    <section
      aria-label={section.heading}
      className="flex flex-col gap-2.5 py-5 first:pt-0 last:pb-0"
    >
      <h2
        data-content=""
        className="m-0 text-[15px] leading-snug font-semibold tracking-[-0.01em] text-ink"
      >
        {section.heading}
      </h2>
      <div data-content="" className="text-body leading-[1.6] text-ink-2">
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
    </section>
  );
}

const whole = (section: PageBodySection) => ({ shown: section.markdown, more: 0 });

const idOf = (section: PageBodySection, sections: readonly PageBodySection[], i: number) =>
  `${sections.slice(0, i).filter((s) => s.heading === section.heading).length}:${section.heading}`;

function firstItems(markdown: string): { shown: string; more: number } {
  const lines = markdown.split("\n");
  const starts = lines.flatMap((line, i) => (/^[-*] /.test(line) ? [i] : []));
  if (starts.length <= TOUCHES_SHOWN) return { shown: markdown, more: 0 };
  return {
    shown: lines.slice(0, starts[TOUCHES_SHOWN]).join("\n").trimEnd(),
    more: starts.length - TOUCHES_SHOWN,
  };
}
