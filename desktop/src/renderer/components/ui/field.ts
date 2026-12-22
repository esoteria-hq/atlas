// The one look of a box the user types in: white, a hairline round it, ink when it has the focus.
// Its size and place are the caller's words after it (`${FIELD_LOOK} w-full px-3 py-2 text-meta`).
export const FIELD_LOOK =
  "rounded-inset border-0 bg-paper-2 font-normal text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)] disabled:opacity-60";

/** The words over a field, in every form and window. */
export const FIELD_LABEL = "text-meta font-medium text-ink-2";

/** A label with its field under it. */
export const FIELD_GROUP = `flex min-w-0 flex-col gap-1.5 ${FIELD_LABEL}`;
