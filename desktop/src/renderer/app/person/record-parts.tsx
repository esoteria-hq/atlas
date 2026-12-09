// The pieces of a Rolodex page: a part under its bold heading, named facts, and a fact's quiet key.
import { Fragment, type ReactNode, useId } from "react";
import { ROVING_ROW } from "../../components/use-roving-list";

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
    <section aria-labelledby={id} className="flex flex-col gap-2.5">
      {aside === undefined ? (
        <h2
          id={id}
          className="m-0 text-[15px] leading-snug font-semibold tracking-[-0.01em] text-ink"
        >
          {label}
        </h2>
      ) : (
        <div className="flex min-h-8 items-center justify-between gap-3 border-b border-hair-2 pb-1.5">
          <h2
            id={id}
            className="m-0 text-[15px] leading-snug font-semibold tracking-[-0.01em] text-ink"
          >
            {label}
          </h2>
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
  content?: boolean;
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

export const present = (facts: readonly (Fact | null)[]) =>
  facts.filter((fact): fact is Fact => fact !== null);
