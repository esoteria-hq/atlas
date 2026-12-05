// The area box (FIX-SPEC-AREAS 4.1, A-R3, A-R11; RULINGS-AREAS S-6): Make's ask frame, one line, the
// page's one invitation. At the left the start key, a ghost key as wide as its own word (200 px at
// most, the fix round's item 4): `Anything`, then the title of every unfinished starter that can run,
// in gallery order. Then the field, whose grey words are the area's own, or a chosen starter's first
// words. At the right the Compose keycaps at rest (hidden while a card is lit), the send key once
// there are words. Return with `Anything` starts a chat with the words; with an unfinished starter,
// with its words then the user's. A starter that acts in another app puts its whole sentence in the
// field as words the user can edit, its title the chip; Return starts it, Escape clears it. Every
// start tells Atlas its area and starter, which the chat keeps. Nothing goes outward from the box.
import { useQueryClient } from "@tanstack/react-query";
import type { FormEvent, KeyboardEvent, Ref } from "react";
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
import { rowAfter } from "../../components/use-roving-list";
import { useNavigator } from "../../store/nav";
import { startSession, useChatStores } from "../session";
import { ANYTHING_MARK, type Area, type ListedStarter, starterMark } from "./areas";
import { followChat, noteStarted } from "./started-here";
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

/** The box once `starter` is pressed in the gallery or chosen from the start key: an unfinished
 * one waits for the rest of its sentence; one that acts puts its whole sentence in the field. */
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

/** Starts a chat from `area`'s page with `text`, telling Atlas the area and the starter; false
 * when the chat could not start. A start's use is recorded for ordering the starts. */
export function useStartHere(
  area: Pick<Area, "id">,
): (text: string, starterId: string | null) => boolean {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const queries = useQueryClient();
  return (text, starterId) => {
    if (!startSession(chat, navigator, text, { from: { area: area.id, starter: starterId } }))
      return false;
    if (starterId) followChat(queries, chat, noteStarted(queries, { area: area.id, starterId }));
    return true;
  };
}

/** The menu's value for `Anything`: no starter id is it. */
const ANY_KEY = "anything";
const choiceKey = (at: number) => `choice-${at}`;

export function AreaBox({
  area,
  choices,
  box,
  onBox,
  disabled,
  rest,
  fieldRef,
}: {
  area: Area;
  /** The unfinished starters of the area that can run, in gallery order: the start key's menu. */
  choices: readonly ListedStarter[];
  box: BoxState;
  onBox: (box: BoxState) => void;
  /** Atlas can't be reached, or its model is off: nothing can start. */
  disabled: boolean;
  /** No card is lit: the Compose keycaps print at rest (A-R3). */
  rest: boolean;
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
    // ArrowDown from a one-line box walks into the page below it, as Make's does.
    if (event.key !== "ArrowDown" || event.currentTarget.value.includes("\n")) return;
    const row = rowAfter(event.currentTarget);
    if (!row) return;
    event.preventDefault();
    row.focus();
  };
  const chosen = box.starter;
  const placeholder = disabled
    ? BOX_OFFLINE
    : chosen && !chosen.whole
      ? starterPlaceholder(chosen.say)
      : (BOX_PLACEHOLDER[area.id] ?? "");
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
            // As wide as its own word, 200 px at most, cut with an ellipsis character (the fix
            // round, item 4): the box's grey words keep their one line at 840.
            title={chosen?.title ?? ANYTHING}
            data-start-key=""
            className="mb-[7px] max-w-[200px] self-end"
          >
            <span className="min-w-0 flex-1 truncate text-left">{chosen?.title ?? ANYTHING}</span>
            <Icon name="down" size="xs" className="size-2.5 text-ink-3" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" aria-label={START_KEY_NAME}>
          <DropdownMenuRadioGroup
            // Each choice is named by its place in the menu: a skill's id never reaches the DOM
            // (A-R10).
            value={chosen ? choiceKey(choices.findIndex((one) => one.id === chosen.id)) : ANY_KEY}
            onValueChange={(value) => {
              const picked = choices.find((_, i) => choiceKey(i) === value);
              onBox(picked ? { starter: picked, words: box.starter ? "" : box.words } : EMPTY_BOX);
            }}
          >
            <DropdownMenuRadioItem value={ANY_KEY} mark={ANYTHING_MARK}>
              {ANYTHING}
            </DropdownMenuRadioItem>
            {choices.map((one, i) => (
              <DropdownMenuRadioItem
                key={one.title}
                value={choiceKey(i)}
                mark={starterMark(area, one)}
              >
                {one.title}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
      <PromptField
        ref={fieldRef}
        aria-label={placeholder}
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
      {/* The page's one invitation at rest (A-R3): the Compose keycaps, hidden while a card is lit,
          then the send key once there are words. */}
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
