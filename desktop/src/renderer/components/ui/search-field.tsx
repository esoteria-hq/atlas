// The one search field a page draws.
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
