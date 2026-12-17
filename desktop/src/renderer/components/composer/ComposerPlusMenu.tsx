// The composer's `+`: attach a file or picture, insert a skill, or mention a file, from one menu.
import { useRef } from "react";
import { Icon } from "../icon";
import { Button } from "../ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";

export function ComposerPlusMenu({
  onAttachFile,
  attachHint,
  onInsertSkill,
  onMentionFile,
  disabled = false,
}: {
  /** Left out where the box takes no files: the row isn't offered. */
  onAttachFile?: (() => void) | undefined;
  /** What the box takes and how big, said on the attach row. */
  attachHint?: string | undefined;
  onInsertSkill: () => void;
  /** Left out where the box can't mention files: the row isn't offered. */
  onMentionFile?: (() => void) | undefined;
  disabled?: boolean | undefined;
}) {
  // A pick that types into the box keeps the caret there, not back on the `+`.
  const typed = useRef(false);
  const typeIn = (into: () => void) => () => {
    typed.current = true;
    into();
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild disabled={disabled}>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label="Add attachment or skill"
          title="Add attachment or skill"
        >
          <Icon name="plus" size="s" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        side="top"
        align="start"
        className="min-w-[220px]"
        onCloseAutoFocus={(event) => {
          if (!typed.current) return;
          typed.current = false;
          event.preventDefault();
        }}
      >
        {onAttachFile && (
          <DropdownMenuItem mark="clip" title={attachHint} onSelect={onAttachFile}>
            Attach file or image
          </DropdownMenuItem>
        )}
        <DropdownMenuItem mark="spark" onSelect={typeIn(onInsertSkill)}>
          <span className="flex-1">Insert skill</span>
          <kbd className="font-mono text-faint text-ink-3">/</kbd>
        </DropdownMenuItem>
        {onMentionFile && (
          <DropdownMenuItem mark="file" onSelect={typeIn(onMentionFile)}>
            <span className="flex-1">Mention file</span>
            <kbd className="font-mono text-faint text-ink-3">@</kbd>
          </DropdownMenuItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
