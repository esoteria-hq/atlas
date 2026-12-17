// The Code workspace's one composer: `@` repository files, `/` skills, and (on the landing) the
// repo, harness and Plan | Build | Auto controls, sending a new job or a follow-up to this one.
import { type FormEvent, useRef, useState } from "react";
import type { SkillView } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import {
  activeMention,
  activeSlashSkill,
  applyMention,
  CodingComposerBar,
  type CodingComposerConfig,
  type MentionItem,
  MentionMenu,
  PinnedSkillChips,
  removeSlashTrigger,
  SlashSkillMenu,
  useMentions,
  useSlashSkills,
} from "../session";

export interface CodeComposerSend {
  prompt: string;
  skills: string[];
}

export function CodeComposer({
  label,
  placeholder,
  onSend,
  config,
  onConfigChange,
  jobId = null,
  hint,
  spacious = false,
  disabled = false,
}: {
  /** The box's accessible name. */
  label: string;
  placeholder: string;
  /** Sends what was written; true clears the box, false keeps it for another try. */
  onSend: (send: CodeComposerSend) => Promise<boolean>;
  /** The landing's repo, harness and mode: with them the composer shows their bar. */
  config?: CodingComposerConfig | undefined;
  onConfigChange?: ((next: CodingComposerConfig) => void) | undefined;
  /** The job a follow-up goes to, whose repository `@` mentions read. */
  jobId?: string | null | undefined;
  /** A quiet word under the box in a session: "Steers the agent" or "Queues a follow-up". */
  hint?: string | undefined;
  spacious?: boolean | undefined;
  disabled?: boolean | undefined;
}) {
  const [text, setText] = useState("");
  const [caret, setCaret] = useState(0);
  const [mentionShutAt, setMentionShutAt] = useState<number | null>(null);
  const [slashShutAt, setSlashShutAt] = useState<number | null>(null);
  const [pick, setPick] = useState(0);
  const [pinned, setPinned] = useState<SkillView[]>([]);
  const [sending, setSending] = useState(false);
  const field = useRef<HTMLTextAreaElement | null>(null);

  const mention = activeMention(text, caret);
  const mentionOpen = mention !== null && mentionShutAt !== mention.start;
  const folder = config?.target?.kind === "folder" ? config.target.path : null;
  const mentionItems = useMentions(
    mention?.query ?? "",
    mentionOpen,
    folder || jobId ? { folder, jobId } : null,
  );
  const slash = mentionOpen ? null : activeSlashSkill(text, caret);
  const slashOpen = slash !== null && slashShutAt !== slash.start;
  const slashItems = useSlashSkills(slash?.query ?? "", slashOpen);
  const listLength = mentionOpen ? mentionItems.length : slashOpen ? slashItems.length : 0;
  const activeIndex = Math.min(pick, Math.max(0, listLength - 1));
  const busy = sending || disabled;
  const ready = text.trim().length > 0 && !busy;

  const putText = (next: string, at: number) => {
    setText(next);
    setCaret(at);
    setPick(0);
    nextFrame(() => {
      const box = field.current;
      if (!box) return;
      box.focus();
      if (box.value === next) box.setSelectionRange(at, at);
    });
  };

  const pickMention = (item: MentionItem) => {
    if (!mention) return;
    const next = applyMention(text, mention, item.label);
    setMentionShutAt(mention.start);
    putText(next.text, next.caret);
  };

  const pickSkill = (skill: SkillView) => {
    setPinned((was) => (was.some((each) => each.id === skill.id) ? was : [...was, skill]));
    if (!slash) return;
    const next = removeSlashTrigger(text, slash);
    setSlashShutAt(null);
    putText(next.text, next.caret);
  };

  const openSkills = () => {
    const next = `${text}${text.length > 0 && !/\s$/.test(text) ? " " : ""}/`;
    setSlashShutAt(null);
    putText(next, next.length);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready) {
      field.current?.focus();
      return;
    }
    setSending(true);
    const sent = await onSend({ prompt: text.trim(), skills: pinned.map((skill) => skill.name) });
    setSending(false);
    if (!sent) return;
    setText("");
    setCaret(0);
    setPinned([]);
    setMentionShutAt(null);
    setSlashShutAt(null);
  };

  const syncCaret = (box: HTMLTextAreaElement) => setCaret(box.selectionStart ?? box.value.length);

  return (
    <div className="relative w-full">
      {(mentionOpen || slashOpen) && (
        <div className="absolute right-0 bottom-full left-0 z-30 mb-2">
          {mentionOpen && mention ? (
            <MentionMenu
              open
              items={mentionItems}
              activeIndex={activeIndex}
              onHoverIndex={setPick}
              onSelect={pickMention}
              query={mention.query}
            />
          ) : slash ? (
            <SlashSkillMenu
              open
              items={slashItems}
              activeIndex={activeIndex}
              pinnedIds={new Set(pinned.map((skill) => skill.id))}
              onHoverIndex={setPick}
              onSelect={pickSkill}
              query={slash.query}
            />
          ) : null}
        </div>
      )}
      <form
        onSubmit={(event) => void submit(event)}
        autoComplete="off"
        className="flex w-full flex-col rounded-[18px] bg-paper-2 shadow-(--shadow-ask) transition-shadow duration-200 field-raise"
      >
        <PinnedSkillChips
          skills={pinned}
          onRemove={(id) => setPinned((was) => was.filter((skill) => skill.id !== id))}
        />
        <div className="flex items-end gap-2 py-1.5 pr-1.5 pl-3.5">
          <PromptField
            ref={field}
            aria-label={label}
            aria-expanded={mentionOpen || slashOpen || undefined}
            aria-haspopup={mentionOpen || slashOpen ? "listbox" : undefined}
            placeholder={placeholder}
            value={text}
            disabled={disabled}
            onChange={(event) => {
              setText(event.target.value);
              setCaret(event.target.selectionStart ?? event.target.value.length);
              setPick(0);
            }}
            onClick={(event) => syncCaret(event.currentTarget)}
            onKeyUp={(event) => syncCaret(event.currentTarget)}
            onSelect={(event) => syncCaret(event.currentTarget)}
            onBlur={() => {
              if (mention) setMentionShutAt(mention.start);
              if (slash) setSlashShutAt(slash.start);
            }}
            onKeyDown={(event) => {
              const listOpen = (mentionOpen && mention) || (slashOpen && slash);
              if (!listOpen) return;
              if (event.key === "Escape") {
                event.preventDefault();
                event.stopPropagation();
                if (mentionOpen && mention) setMentionShutAt(mention.start);
                else if (slash) setSlashShutAt(slash.start);
                return;
              }
              if (listLength === 0) return;
              if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault();
                const step = event.key === "ArrowDown" ? 1 : listLength - 1;
                setPick((activeIndex + step) % listLength);
                return;
              }
              const picks =
                (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) ||
                event.key === "Tab";
              if (!picks) return;
              event.preventDefault();
              if (mentionOpen) {
                const chosen = mentionItems[activeIndex];
                if (chosen) pickMention(chosen);
                return;
              }
              const chosen = slashItems[activeIndex];
              if (chosen) pickSkill(chosen);
            }}
            className={cn(
              "flex-1 py-1.5 text-[0.875rem] leading-[22px]",
              spacious && "min-h-[72px]",
            )}
          />
          <Button
            type="submit"
            variant={ready ? "primary" : "ghost"}
            size="icon"
            aria-label={sending ? "Sending" : "Send"}
            title="Send"
            disabled={busy}
          >
            <Icon name="up" size="s" />
          </Button>
        </div>
        {config && onConfigChange ? (
          <CodingComposerBar
            config={config}
            disabled={busy}
            onChange={onConfigChange}
            onTriggerSkills={openSkills}
          />
        ) : (
          <div className="flex items-center gap-1.5 border-t border-hair-2 px-3 py-1.5">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={busy}
              onMouseDown={(event) => event.preventDefault()}
              onClick={openSkills}
            >
              / Skills
            </Button>
            <span className="min-w-0 flex-1 truncate text-faint text-ink-3">
              {hint ?? "@ to mention a file"}
            </span>
          </div>
        )}
      </form>
    </div>
  );
}
