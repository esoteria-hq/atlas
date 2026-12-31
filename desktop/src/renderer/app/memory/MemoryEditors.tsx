// What Memory edits with: a line's words in a box, and a box that adds a line to a section.
import type { FormEvent } from "react";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { useOffline } from "../../store/reach";
import { isQuestion, OFF } from "./memory-parts";

export function LineEditor({
  label,
  text,
  onText,
  maxLength = 1200,
  busy,
  onSave,
  onCancel,
}: {
  label: string;
  text: string;
  onText: (text: string) => void;
  maxLength?: number;
  busy: boolean;
  onSave: () => void;
  onCancel: () => void;
}) {
  const offline = useOffline();
  return (
    <form
      className="flex flex-wrap gap-1.5"
      onSubmit={(event) => {
        event.preventDefault();
        onSave();
      }}
    >
      <Textarea
        aria-label={`Edit ${label}`}
        value={text}
        required
        maxLength={maxLength}
        {...actsOnReturn}
        autoFocus
        rows={2}
        onChange={(event) => onText(event.target.value)}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Escape") {
            event.preventDefault();
            onCancel();
          } else if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            if (text.trim() && !busy && !offline) onSave();
          }
        }}
        size="grows"
        className="basis-full"
      />
      <Button keepWidth type="submit" variant="primary" size="sm" disabled={busy || offline}>
        {busy ? "Saving…" : "Save"}
      </Button>
      <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={onCancel}>
        Cancel
      </Button>
    </form>
  );
}

/** A line added to a section; one ending in "?" is asked (`onAsk`) instead, never kept. */
export function AddLine({
  value,
  onValue,
  maxLength,
  placeholder,
  label,
  keyLabel,
  busy,
  onAsk,
  onAdd,
}: {
  value: string;
  onValue: (value: string) => void;
  maxLength?: number | undefined;
  placeholder: string;
  label: string;
  keyLabel: string;
  busy: boolean;
  onAsk: (question: string) => boolean;
  onAdd: () => void;
}) {
  const offline = useOffline();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const words = value.trim();
    if (!words || busy || offline) return;
    if (!isQuestion(words)) onAdd();
    else if (onAsk(words)) onValue("");
  };
  return (
    <form
      autoComplete="off"
      onSubmit={submit}
      className="flex min-h-11 items-center gap-1.5 rounded-[10px] bg-paper-2 py-1 pr-1 pl-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)] field-raise"
    >
      <input
        value={value}
        onChange={(event) => onValue(event.target.value)}
        maxLength={maxLength}
        placeholder={placeholder}
        aria-label={label}
        className="min-w-0 flex-1 bg-transparent text-body outline-none placeholder:text-ink-3"
      />
      <Button
        type="submit"
        variant="ghost"
        size="icon-sm"
        aria-label={keyLabel}
        title={offline ? OFF : keyLabel}
        disabled={busy || offline || !value.trim()}
      >
        <Icon name="plus" size="s" />
      </Button>
    </form>
  );
}
