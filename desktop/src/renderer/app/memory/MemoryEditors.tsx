// What Memory edits with (old Atlas apps/desktop/src/renderer/views/atlas/MemoryLineEditor.tsx
// and MemoryScreen.tsx `AddLine`): a line's words in a box with Save and Cancel, and a box that
// adds a line to a section, where a question is asked rather than kept.
import type { FormEvent } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { useOffline } from "../../store/reach";
import { isQuestion, OFF } from "./memory-parts";

/** A line's words in a box: Save, or Cancel to leave it as it was. */
export function LineEditor({
  label,
  text,
  onText,
  maxLength = 1200,
  busy,
  onSave,
  onCancel,
}: {
  /** What the line is, which names the box ("Edit About you"). */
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
      className="mt-3 flex flex-wrap gap-2"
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
        rows={3}
        onChange={(event) => onText(event.target.value)}
        variant="paper"
        size="lines"
        className="mt-1.5 mb-1"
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

/** A line added to a section, with the section's own key (Add, Remember, Keep it). A line that
 * ends in "?" is a question: it is asked (`onAsk`, true once on its way, which empties the box),
 * never kept as a line Atlas reads. */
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
  maxLength?: number;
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
