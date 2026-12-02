// A session's row as a field holding its name: Enter or leaving it renames, Escape keeps the name.
import { type KeyboardEvent, useRef, useState } from "react";

export function RenameField({
  name,
  onDone,
}: {
  name: string;
  onDone: (title: string | null) => void;
}) {
  const [draft, setDraft] = useState(name);
  // The field may blur as it goes away after Enter or Escape; only the first ending counts.
  const ended = useRef(false);
  const end = (title: string | null) => {
    if (ended.current) return;
    ended.current = true;
    onDone(title);
  };
  const keyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      end(draft.trim());
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      end(null);
    }
  };
  return (
    <input
      aria-label={`Rename ${name}`}
      // The rep asked to rename: the field takes the keyboard straight away.
      autoFocus
      maxLength={100}
      value={draft}
      onChange={(event) => setDraft(event.target.value)}
      onFocus={(event) => event.target.select()}
      onKeyDown={keyDown}
      onBlur={() => end(draft.trim())}
      className="h-[30px] w-full rounded-lg bg-paper-2 px-2.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-ink-3)] outline-none"
    />
  );
}
