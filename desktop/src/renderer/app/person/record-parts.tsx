// The pieces of a Rolodex page (old Atlas paper `.kv`): a part of the page under its label; facts,
// each named, with where it came from under it; and the quiet key a fact carries.
import { Fragment, type ReactNode, useId } from "react";
import { SectionLabel } from "../../components/page";
import { ROVING_ROW } from "../../components/use-roving-list";

/** A part of a Rolodex page, on the page (R52): no box, no shadow, its label R23's. With `aside`,
 * the label heads a line of its own, a hairline under it, with `aside` at its end (R111). */
export function PageSection({
  label,
  aside,
  children,
}: {
  label: ReactNode;
  aside?: ReactNode;
  children?: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      {aside === undefined ? (
        <SectionLabel id={id}>{label}</SectionLabel>
      ) : (
        <div className="flex min-h-8 items-center justify-between gap-3 border-b border-hair-2 pb-1">
          <SectionLabel id={id}>{label}</SectionLabel>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export interface Fact {
  term: string;
  value: ReactNode;
  /** Its value is the user's own data, not Atlas's words (R133: `data-content`). */
  content?: boolean;
  /** Where it came from, and its keys. */
  from?: ReactNode;
}

export function Facts({ facts }: { facts: readonly Fact[] }) {
  return (
    <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-meta">
      {facts.map((fact, i) => (
        <Fragment key={`${i}-${fact.term}`}>
          <dt className="text-ink-3">{fact.term}</dt>
          <dd className="m-0 min-w-0 [overflow-wrap:anywhere]">
            {fact.content ? <span data-content="">{fact.value}</span> : fact.value}
            {fact.from && (
              <span className="block text-[max(10px,0.6875rem)] text-ink-3">{fact.from}</span>
            )}
          </dd>
        </Fragment>
      ))}
    </dl>
  );
}

/** A quiet key inside a fact's line or a dated row. */
export function Quiet({
  label,
  onClick,
  children,
}: {
  label?: string;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      {...ROVING_ROW}
      aria-label={label}
      onClick={onClick}
      className="text-ink-2 underline decoration-hair underline-offset-[3px] [@media(hover:hover)]:hover:text-ink"
    >
      {children}
    </button>
  );
}

/** The facts there are. */
export const present = (facts: readonly (Fact | null)[]) =>
  facts.filter((fact): fact is Fact => fact !== null);
