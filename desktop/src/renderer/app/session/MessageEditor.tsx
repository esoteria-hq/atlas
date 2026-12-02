// One of the rep's messages turned into an editor, in the composer's paper frame: Enter sends it
// again, Shift+Enter starts a new line, Escape puts it back as it was.
import { type FormEvent, useLayoutEffect, useRef, useState } from "react";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";

export function MessageEditor({
  text,
  canSend,
  onSend,
  onCancel,
}: {
  text: string;
  canSend: boolean;
  /** False when the edit couldn't go; the editor then stays open. */
  onSend: (text: string) => boolean;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState(text);
  const field = useRef<HTMLTextAreaElement | null>(null);

  // The rep asked to edit: the caret goes to the end of what they wrote.
  useLayoutEffect(() => {
    const element = field.current;
    element?.focus();
    element?.setSelectionRange(element.value.length, element.value.length);
  }, []);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (canSend && draft.trim()) onSend(draft);
  };

  return (
    <form
      onSubmit={submit}
      className="flex w-full flex-col gap-2 rounded-paper bg-paper-2 p-2.5 shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
    >
      <PromptField
        ref={field}
        aria-label="Your message"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Escape") return;
          event.preventDefault();
          event.stopPropagation();
          onCancel();
        }}
        className="w-full px-1 text-[0.875rem] leading-[22px]"
      />
      <div className="flex justify-end gap-1.5">
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" size="sm" disabled={!canSend || !draft.trim()}>
          Send
        </Button>
      </div>
    </form>
  );
}
