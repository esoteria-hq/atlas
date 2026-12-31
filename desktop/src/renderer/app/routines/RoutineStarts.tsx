// Where a routine starts on Routines: the page's say box with its template menu, and
// Ideas that fit your apps.
import { AskFloat, SayOpen } from "../../components/ask-float";
import type { FormEvent } from "react";
import { useKeptAsk } from "../page-ask/use-page-ask";
import type { Routine, RoutineTemplate } from "../../api/routines";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { Icon, type IconName } from "../../components/icon";
import { Plate } from "../../components/plate";
import { Button, buttonVariants } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { PromptField } from "../../components/ui/prompt-field";
import { ROVING_ROW } from "../../components/use-roving-list";
import { CardGroup } from "./CardGroup";
import { iconFor, looksOf, MARKS } from "./looks";
import { cronRhythm, saidCron } from "./rhythm";
import { RhythmMark } from "./RhythmMark";
import "./routine-card.css";
import { PAGE_WORDS, allOf } from "./routine-words";
import { $ghost, $lit, lights } from "./week-lit";

/** The routine being typed, on the week before it is made. */
const SAYING = "saying";
const IDEAS = 4;

export const markOf = (t: RoutineTemplate): IconName => MARKS[t.id] ?? "repeat";

export function ideasFrom(
  templates: readonly RoutineTemplate[],
  routines: readonly Pick<Routine, "id" | "name" | "on" | "builtIn">[],
): RoutineTemplate[] {
  const taken = new Set(routines.filter((r) => !r.builtIn).map((r) => r.name.toLowerCase()));
  const doing = new Set(routines.filter((r) => r.builtIn && r.on).map((r) => r.id));
  return templates.filter(
    (t) =>
      t.fits &&
      !t.suggestion &&
      !(t.doneBy && doing.has(t.doneBy)) &&
      !taken.has(t.name.toLowerCase()),
  );
}

export function SayBox({
  templates,
  menu,
  onMenu,
  onSay,
  onPick,
}: {
  templates: readonly RoutineTemplate[];
  menu: boolean;
  onMenu: (open: boolean) => void;
  onSay: (sentence: string) => void;
  onPick: (template: RoutineTemplate) => void;
}) {
  const [text, setText] = useKeptAsk("ask:routines");
  const said = text.trim();
  /** The words show on the week as they are typed, once they name a day and a time. */
  const type = (words: string) => {
    setText(words);
    const cron = saidCron(words);
    const looks = looksOf(iconFor(words) ?? "repeat");
    $ghost.set(cron ? { ...looks, id: SAYING, name: "New routine", cron } : null);
    $lit.set(cron ? SAYING : null);
  };
  const send = (event: FormEvent) => {
    event.preventDefault();
    onSay(said);
    type("");
  };
  return (
    <AskFloat drafted={said.length > 0} says={<SayOpen words={PAGE_WORDS.asks} />}>
      <AskFrame onSubmit={send}>
        <PromptField
          aria-label={PAGE_WORDS.say}
          placeholder={PAGE_WORDS.sayExample}
          value={text}
          maxLength={6000}
          onChange={(event) => type(event.target.value)}
          className="flex-1 self-center py-2 text-base leading-6"
        />
        <DropdownMenu open={menu} onOpenChange={onMenu}>
          <DropdownMenuTrigger
            aria-label={PAGE_WORDS.templates}
            className={buttonVariants({ variant: "faint", size: "icon", className: "my-0.5" })}
          >
            <Icon name="plus" size="s" />
          </DropdownMenuTrigger>
          <DropdownMenuContent
            aria-label={PAGE_WORDS.templates}
            align="start"
            className="max-h-(--radix-dropdown-menu-content-available-height) w-[360px] max-w-[calc(100vw-32px)] overflow-y-auto"
          >
            <span className="px-2.5 pt-1.5 pb-1 text-faint font-medium text-ink-3">
              {PAGE_WORDS.startFrom}
            </span>
            {templates.map((t) => (
              <DropdownMenuItem
                key={t.name}
                onSelect={() => onPick(t)}
                className="h-auto flex-col items-start gap-0.5 py-2"
              >
                <span className="text-body font-medium text-ink">{t.name}</span>
                <span className="text-faint text-ink-3">{t.description}</span>
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
        <AskSend ready={said.length > 0} label={PAGE_WORDS.send} />
      </AskFrame>
    </AskFloat>
  );
}

export function Ideas({
  ideas,
  all,
  onPick,
  onAll,
}: {
  ideas: readonly RoutineTemplate[];
  all: number;
  onPick: (template: RoutineTemplate) => void;
  onAll: () => void;
}) {
  if (ideas.length === 0) return null;
  return (
    <CardGroup
      name={PAGE_WORDS.ideas}
      keys={
        <Button type="button" variant="ghost" size="sm" onClick={onAll}>
          {allOf(all)}
        </Button>
      }
    >
      {ideas.slice(0, IDEAS).map((t) => {
        const looks = looksOf(markOf(t));
        const cron = saidCron(t.sentence);
        const id = `idea:${t.id}`;
        return (
          <li
            key={t.id}
            data-of={id}
            data-walk-item={looks.light}
            className="flex w-[248px] flex-none list-none"
            {...lights(id, cron ? { ...looks, id, name: t.name, cron } : null)}
          >
            <button
              data-raw="tile"
              type="button"
              {...ROVING_ROW}
              onClick={() => onPick(t)}
              title={t.uses ? `${t.description} Uses ${t.uses}.` : t.description}
              data-light={looks.light}
              className="routine-card leaf group"
            >
              <span className="routine-head">
                <Plate icon={looks.icon} size="m" />
              </span>
              {cron && (
                <span className="routine-rhythm">
                  <RhythmMark of={cronRhythm(cron)} size="l" />
                </span>
              )}
              <span className="routine-words">
                <span className="text-row leading-[1.3] font-medium text-ink">{t.name}</span>
                <span className="line-clamp-4 text-meta leading-[1.4] text-ink-3">
                  {t.description}
                </span>
              </span>
              <span className="routine-foot">
                <span className="min-w-0 flex-1 truncate">
                  {t.uses && (
                    <>
                      <span className="sr-only">Uses </span>
                      {t.uses}
                    </>
                  )}
                </span>
                <Icon name="plus" size="s" className="mr-1.5 text-ink-2" />
              </span>
            </button>
          </li>
        );
      })}
    </CardGroup>
  );
}
