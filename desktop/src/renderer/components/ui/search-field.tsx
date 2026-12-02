// The one search field a page draws (REDESIGN-R5 15.4, R24): 36 px tall, corner 10, the line
// shadow, a 14 px glass 12 px in, the placeholder in the third ink. Focused, the line becomes ink.
// Rolodex, What Atlas did and Connectors draw it; the rail's "Search or ask" row is the command
// menu's key and stays its own.
import type { FormEvent, ReactNode, Ref } from "react";
import { cn } from "../../lib/utils";
import { Icon } from "../icon";
import { rowAfter } from "../use-roving-list";

export function SearchField({
  value,
  onValue,
  placeholder,
  label,
  onSubmit,
  anchor,
  formAnchor,
  inputRef,
  search = true,
  type = "text",
  end,
  className,
}: {
  value: string;
  onValue: (value: string) => void;
  placeholder: string;
  /** The field's accessible name. */
  label: string;
  /** Return in the field (the form's submit); by default nothing happens. */
  onSubmit?: (event: FormEvent) => void;
  /** Its row in the app map (`atlas/ui_map.json`), on the field. */
  anchor?: string;
  /** Its row in the app map, on the whole field (Connectors' is the form). */
  formAnchor?: string;
  inputRef?: Ref<HTMLInputElement>;
  /** The form is a search landmark (false where the page already has one). */
  search?: boolean;
  /** `search` where the page's own tests and readers know it as a search box (Connectors). */
  type?: "text" | "search";
  /** A key at the field's right end (Connectors' Clear). */
  end?: ReactNode;
  className?: string;
}) {
  return (
    <form
      role={search ? "search" : undefined}
      autoComplete="off"
      data-search-field=""
      data-ui-anchor={formAnchor}
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit?.(event);
      }}
      className={cn(
        "flex h-9 min-w-0 items-center gap-2 rounded-[10px] bg-paper-2 pr-1 pl-3 shadow-(--shadow-line) transition-shadow duration-[120ms] field-raise",
        className,
      )}
    >
      <Icon name="search" size="xs" className="size-3.5 flex-none text-ink-3" />
      <input
        ref={inputRef}
        type={type}
        spellCheck={false}
        value={value}
        onChange={(event) => onValue(event.target.value)}
        placeholder={placeholder}
        aria-label={label}
        data-ui-anchor={anchor}
        onKeyDown={(event) => {
          // ArrowDown goes to the first row of the list under the field (R54).
          if (event.key !== "ArrowDown" || event.nativeEvent.isComposing) return;
          const row = rowAfter(event.currentTarget);
          if (!row) return;
          event.preventDefault();
          row.focus();
        }}
        className="h-full min-w-0 flex-1 bg-transparent pr-2 text-body outline-none placeholder:text-ink-3 [&::-webkit-search-cancel-button]:appearance-none"
      />
      {end}
    </form>
  );
}
