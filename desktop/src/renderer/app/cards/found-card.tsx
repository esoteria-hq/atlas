// The parts every card of what Atlas found shares (a flight, a table, a sender list): its head,
// with the plate in the margin as on any card, the choices it offers as chips, and its foot, what
// opens it at the left and what is done with it at the right.
import type { ComponentProps, CSSProperties, ReactNode } from "react";
import { CardHead, CardHeading, CardSub } from "../../components/card-frame";
import { Icon, type IconName } from "../../components/icon";
import { buttonVariants } from "../../components/ui/button";
import { cn } from "../../lib/utils";

export function FoundHead({
  icon,
  kind,
  title,
  sub,
  figure,
  under,
  tag,
}: {
  icon: IconName;
  /** Its state, at the head's end in place of a figure. */
  tag?: ReactNode;
  /** What it is, for a screen reader: the plate says it to everyone else. */
  kind: string;
  title: string;
  sub?: string | undefined;
  /** Its price or its total, at the head's end, and the few words under it. */
  figure?: string | null | undefined;
  under?: ReactNode;
}) {
  return (
    <header className="flex min-h-10 min-w-0 flex-col justify-center gap-0.5 [&>[data-plain]]:min-h-0 [&>[data-plain]]:items-start">
      <CardHead
        icon={icon}
        kind={kind}
        plain
        title={<CardHeading>{title}</CardHeading>}
        tag={
          tag ??
          ((figure || under) && (
            <span className="flex flex-col items-end text-right">
              {figure && (
                <span className="text-title font-medium text-ink select-text">{figure}</span>
              )}
              {under && <span className="text-faint text-ink-3 select-text">{under}</span>}
            </span>
          ))
        }
      />
      {sub && <CardSub>{sub}</CardSub>}
    </header>
  );
}

/** Facts of a few words, side by side, each under its label. */
export function FoundFacts({ facts }: { facts: readonly { label: string; value: string }[] }) {
  return (
    <dl className="m-0 grid grid-cols-2 gap-x-6 gap-y-2 text-meta leading-[1.45] @min-[680px]/card:grid-cols-4">
      {facts.map(({ label, value }) => (
        <div key={label} className="min-w-0">
          <dt className="text-faint text-ink-3">{label}</dt>{" "}
          <dd className="m-0 text-ink select-text [overflow-wrap:anywhere]">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** One of a few to pick: a hairline until it is chosen, then a line of ink. */
export function PickChip({
  picked,
  className,
  ...props
}: Omit<ComponentProps<"button">, "type"> & { picked: boolean }) {
  return (
    <button
      type="button"
      data-raw="chip"
      aria-pressed={picked}
      className={cn(
        "inline-flex h-[30px] items-center gap-1.5 rounded-[10px] bg-paper-2 px-2.5 text-meta font-medium transition-[box-shadow,color,scale] duration-150 ease-paper active:scale-[0.97] disabled:opacity-50 motion-reduce:transition-none",
        picked
          ? "text-ink shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
          : "text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)] hover:text-ink hover:shadow-[inset_0_0_0_1px_var(--color-ink-4)]",
        className,
      )}
      {...props}
    />
  );
}

/** What folds a part of the card away, as Details does on a card to approve. */
export function FoldKey({
  open,
  onToggle,
  label,
  controls,
  children,
}: {
  open: boolean;
  onToggle: () => void;
  controls?: string | undefined;
  label?: string | undefined;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      data-raw="word"
      aria-expanded={open}
      aria-label={label}
      aria-controls={controls}
      onClick={onToggle}
      className="flex h-[30px] flex-none items-center gap-1 text-meta text-ink-3 select-none hover:text-ink-2"
    >
      {children}
      <Icon
        name="down"
        size="s"
        className={cn(
          "flex-none transition-transform motion-reduce:transition-none",
          open && "rotate-180",
        )}
      />
    </button>
  );
}

/** `url` opens its page; `left` is what folds; the keys stand at the right, the main one last. */
export function FoundFoot({
  url,
  open = "Open",
  left,
  children,
}: {
  url?: string | null | undefined;
  open?: string | undefined;
  left?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="mt-0.5 flex min-h-8 flex-wrap items-center justify-between gap-x-4 gap-y-2 select-none">
      <div className="flex min-w-0 items-center gap-3.5">{left}</div>
      <div className="ml-auto flex flex-wrap items-center justify-end gap-1.5">
        {url && (
          <a
            href={url}
            target="_blank"
            rel="noreferrer"
            className={buttonVariants({ variant: "quiet", size: "sm" })}
          >
            {open}
          </a>
        )}
        {children}
      </div>
    </div>
  );
}

/** Ink, fainter for each lesser part of a whole. */
const PARTS = [100, 72, 50, 34, 24, 16] as const;
export const partOf = (index: number): CSSProperties => ({
  background: `color-mix(in srgb, var(--color-ink) ${PARTS[Math.min(Math.abs(index), PARTS.length - 1)] ?? 16}%, var(--color-paper-3))`,
});
