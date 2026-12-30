// The area page's box: Make's ask frame, one line, the page's one invitation. At the
// left the start key, a ghost key as wide as its own word (200 px at most): `Anything`, then the
// title of every unfinished starter that can run, in gallery order. Then the field, whose grey
// words are the area's own, a chosen starter's first words, or what the start under the pointer
// would say. At the right the Compose keycaps at
// rest (hidden while a card is lit), the send key once there are words. Return with `Anything`
// starts a chat with the words; with an unfinished starter, with its words then the user's. A
// starter that acts in another app puts its whole sentence in the field as words the user can edit,
// its title the chip; Return starts it, Escape clears it. Every start tells Atlas its area and
// starter, which the chat keeps. Nothing goes outward from the box.
import { type FormEvent, type KeyboardEvent, type Ref, useState } from "react";
import { useKeptAsk } from "../page-ask/use-page-ask";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { PromptField } from "../../components/ui/prompt-field";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import { ANYTHING_MARK, type Area, type ListedStarter, starterMark } from "./areas";
import {
  ANYTHING,
  BOX_OFFLINE,
  BOX_PLACEHOLDER,
  START,
  START_KEY_NAME,
  starterPlaceholder,
} from "./work-words";

/** What the box holds: the starter chosen as its start key (null: `Anything`) and the words. */
export interface BoxState {
  starter: ListedStarter | null;
  words: string;
}

export const EMPTY_BOX: BoxState = { starter: null, words: "" };

/** A box whose words are there when the user comes back to its page. */
export function useKeptBox<T extends BoxState>(keep: string, empty: T): [T, (next: T) => void] {
  const [words, setWords] = useKeptAsk(keep);
  const [rest, setRest] = useState(empty);
  return [
    { ...rest, words },
    (next) => {
      setRest(next);
      setWords(next.words);
    },
  ];
}

/** An unfinished starter waits for the rest of its words; one that acts fills the field whole. */
export function boxWith(starter: ListedStarter): BoxState {
  return { starter, words: starter.acts && starter.whole ? starter.say : "" };
}

/** The words a start sends: the box's alone, or an unfinished starter's then the box's. */
export function sentFrom({ starter, words }: BoxState): string {
  if (!starter || starter.whole) return words.trim();
  return `${starter.say}${words.trim()}`;
}

/** The box's state after Escape; the same object when Escape has nothing to undo. */
export function escaped(box: BoxState): BoxState {
  if (!box.starter) return box;
  if (box.starter.whole) return EMPTY_BOX;
  return box.words ? box : EMPTY_BOX;
}

/** Starts a chat from `area`'s page with `text`, telling Atlas the area and the starter, which the
 * chat keeps (its use orders the starts, `can.list`); false when the chat could not start. */
export function useStartHere(
  area: Pick<Area, "id">,
): (text: string, starterId: string | null) => boolean {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  return (text, starterId) =>
    startSession(chat, navigator, text, { from: { area: area.id, starter: starterId } });
}

const ANY_KEY = "anything";

export function AreaBox({
  area,
  choices,
  box,
  onBox,
  disabled,
  rest,
  hint = null,
  onUp,
  fieldRef,
}: {
  area: Area;
  choices: readonly ListedStarter[];
  box: BoxState;
  onBox: (box: BoxState) => void;
  disabled: boolean;
  rest: boolean;
  /** What the start under the pointer would say. */
  hint?: string | null;
  /** An arrow out of the field, to the lane over it. True when it went. */
  onUp: () => boolean;
  fieldRef?: Ref<HTMLTextAreaElement>;
}) {
  const start = useStartHere(area);
  const ready = !disabled && box.words.trim().length > 0;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!ready) return;
    if (start(sentFrom(box), box.starter?.id ?? null)) onBox(EMPTY_BOX);
  };
  const keys = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Escape") {
      const next = escaped(box);
      if (next === box) return;
      event.preventDefault();
      event.stopPropagation();
      onBox(next);
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    if (event.currentTarget.value.includes("\n")) return;
    if (onUp()) event.preventDefault();
  };
  const chosen = box.starter;
  const placeholder = disabled
    ? BOX_OFFLINE
    : chosen && !chosen.whole
      ? starterPlaceholder(chosen.say)
      : (hint ?? BOX_PLACEHOLDER[area.id] ?? "");
  return (
    <AskFrame onSubmit={submit}>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={disabled}
            aria-label={`${START_KEY_NAME}: ${chosen?.title ?? ANYTHING}`}
            title={chosen?.title ?? ANYTHING}
            data-start-key=""
            className="mb-[5px] max-w-[200px] self-end"
          >
            <span className="min-w-0 flex-1 truncate text-left">{chosen?.title ?? ANYTHING}</span>
            <Icon name="down" size="xs" className="size-2.5 text-ink-3" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" aria-label={START_KEY_NAME}>
          <DropdownMenuRadioGroup
            value={chosen?.id ?? ANY_KEY}
            onValueChange={(value) => {
              const picked = choices.find((one) => one.id === value);
              onBox(picked ? { starter: picked, words: box.starter ? "" : box.words } : EMPTY_BOX);
            }}
          >
            <DropdownMenuRadioItem value={ANY_KEY} mark={ANYTHING_MARK}>
              {ANYTHING}
            </DropdownMenuRadioItem>
            {choices.map((one) => (
              <DropdownMenuRadioItem key={one.title} value={one.id} mark={starterMark(area, one)}>
                {one.title}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
      <PromptField
        ref={fieldRef}
        aria-label={disabled || chosen ? placeholder : (BOX_PLACEHOLDER[area.id] ?? "")}
        data-area-box=""
        data-search-field=""
        placeholder={placeholder}
        disabled={disabled}
        dir="auto"
        value={box.words}
        onChange={(event) => onBox({ ...box, words: event.target.value })}
        onKeyDown={keys}
        className="flex-1 self-center py-2 text-base leading-6"
      />
      {ready || !rest ? (
        <AskSend ready={ready} label={START} rest={false} />
      ) : (
        <span data-ask-cue="" className="contents">
          <AskSend ready={false} label={START} />
        </span>
      )}
    </AskFrame>
  );
}
