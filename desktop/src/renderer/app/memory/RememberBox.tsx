// The box of What Atlas knows: words to remember, and the part they will be kept in. A
// question is asked instead.
import type { RefObject } from "react";
import { AskFrame, VoiceKeysHint } from "../../components/ask-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { useNarrowerThan } from "../../lib/use-window-width";
import { useOffline } from "../../store/reach";
import { ADDABLE, type Addable } from "./memory-kinds";
import { isQuestion } from "./memory-parts";

export function RememberBox({
  field,
  text,
  onText,
  into,
  onInto,
  busy,
  onKeep,
}: {
  field: RefObject<HTMLInputElement | null>;
  text: string;
  onText: (text: string) => void;
  into: Addable;
  onInto: (into: Addable) => void;
  busy: boolean;
  onKeep: () => void;
}) {
  const offline = useOffline();
  const narrow = useNarrowerThan(1_180);
  const asked = "Tell Atlas something to remember";
  const typed = text.trim() !== "";
  const asks = isQuestion(text);
  return (
    <AskFrame
      onSubmit={(event) => {
        event.preventDefault();
        onKeep();
      }}
    >
      <input
        ref={field}
        data-page-act=""
        aria-label={asked}
        placeholder={narrow ? asked : `${asked}, like “${into.like}”`}
        value={text}
        maxLength={into.kind === "business" ? 600 : 400}
        onChange={(event) => onText(event.target.value)}
        className="h-10 min-w-0 flex-1 bg-transparent text-row outline-none placeholder:text-ink-3"
      />
      <span className="flex h-10 flex-none items-center gap-1.5 pr-1">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy}
              aria-label={`Keep in: ${into.name}`}
            >
              {into.name}
              <Icon name="down" size="xs" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent aria-label="Keep in" align="end">
            {ADDABLE.map((one) => (
              <DropdownMenuItem
                key={one.kind}
                aria-current={one.kind === into.kind || undefined}
                onSelect={() => onInto(one)}
                className="h-[30px]"
              >
                {one.name}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
        {typed || busy ? (
          <Button keepWidth type="submit" variant="primary" size="sm" disabled={busy || offline}>
            {busy ? "Saving…" : asks ? "Ask" : "Remember"}
          </Button>
        ) : (
          <VoiceKeysHint />
        )}
      </span>
    </AskFrame>
  );
}
