// The box a question card's own answer is written in, at the start of its last row: led by the pen,
// or, on a question that takes files, by the paperclip that attaches them (QuestionFiles'
// AttachKey), next to the words the user would otherwise type (the user, 2026-10-23).
import type { ReactNode, Ref } from "react";
import { Icon } from "../../components/icon";

export function AnswerBox({
  ref,
  label,
  value,
  disabled,
  maxLength,
  attach,
  onChange,
  onEnter,
}: {
  ref?: Ref<HTMLInputElement>;
  /** Its placeholder and what a screen reader calls it. */
  label: string;
  value: string;
  disabled: boolean;
  maxLength?: number;
  /** The paperclip, in the pen's place, for a question answered with a file. */
  attach?: ReactNode;
  onChange: (words: string) => void;
  onEnter?: () => void;
}) {
  return (
    <div className="flex min-w-[12rem] flex-1 items-center gap-0.5 rounded-[10px] bg-paper py-0.5 pr-1 pl-1 text-ink-3 field-raise">
      {attach ?? (
        <span className="flex size-7 flex-none items-center justify-center">
          <Icon name="pen" size="s" />
        </span>
      )}
      <input
        ref={ref}
        type="text"
        value={value}
        disabled={disabled}
        maxLength={maxLength}
        onChange={(event) => onChange(event.target.value)}
        aria-label={label}
        placeholder={label}
        onKeyDown={(event) => {
          if (event.key !== "Enter" || !onEnter) return;
          event.preventDefault();
          onEnter();
        }}
        className="min-w-0 flex-1 border-0 bg-transparent px-1 py-1.5 text-ink outline-none placeholder:text-ink-3"
      />
    </div>
  );
}
