// A row of a first launch's choice (Which AI, Connect your mail and calendar): the choice's mark,
// its name over a line of what it is or where it stands, and its key on the right.
import type { ReactNode } from "react";

export function ChoiceRow({
  mark,
  title,
  says,
  ready = false,
  children,
}: {
  mark: ReactNode;
  title: string;
  says: ReactNode;
  ready?: boolean;
  children: ReactNode;
}) {
  return (
    <li
      aria-label={title}
      className="flex items-center gap-3.5 rounded-paper-2 bg-paper-2 px-[18px] py-4 text-left shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <span
        aria-hidden="true"
        className="grid size-9 flex-none place-items-center rounded-paper bg-paper-3 text-ink-2"
      >
        {mark}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-body font-bold text-ink">{title}</span>
        <span className={ready ? "text-meta text-done" : "text-meta text-ink-3"}>{says}</span>
      </span>
      {children}
    </li>
  );
}
