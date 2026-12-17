// The composer's `+`: attach a file or picture, insert a skill, or mention a file, from one menu.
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
  onInsertSkill,
  onMentionFile,
  disabled = false,
}: {
  onAttachFile: () => void;
  onInsertSkill: () => void;
  /** Left out where the box can't mention files: the row isn't offered. */
  onMentionFile?: (() => void) | undefined;
  disabled?: boolean | undefined;
}) {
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
      <DropdownMenuContent side="top" align="start" className="min-w-[220px]">
        <DropdownMenuItem mark="clip" onSelect={onAttachFile}>
          Attach file or image
        </DropdownMenuItem>
        <DropdownMenuItem mark="spark" onSelect={onInsertSkill}>
          <span className="flex-1">Insert skill</span>
          <kbd className="font-mono text-faint text-ink-3">/</kbd>
        </DropdownMenuItem>
        {onMentionFile && (
          <DropdownMenuItem mark="file" onSelect={onMentionFile}>
            <span className="flex-1">Mention file</span>
            <kbd className="font-mono text-faint text-ink-3">@</kbd>
          </DropdownMenuItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
