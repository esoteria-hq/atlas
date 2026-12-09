// Where a routine starts on Routines: the say box with its template menu and chips, and Ideas
// that fit your apps.
import { type FormEvent, useState } from "react";
import type { Routine, RoutineTemplate } from "../../api/routines";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { Icon, type IconName } from "../../components/icon";
import { Section } from "../../components/page";
import { Button, buttonVariants } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { PromptField } from "../../components/ui/prompt-field";
import { ROVING_ROW } from "../../components/use-roving-list";
import { PAGE_WORDS, allOf } from "./routine-words";

const CHIPS = 4;
const IDEAS = 4;

const MARKS: Readonly<Record<string, IconName>> = {
  "replies-i-owe": "mail",
  "meeting-prep": "cal",
  "week-ahead": "list",
  "pipeline-recap": "trend",
  "deals-gone-quiet": "trend",
  "customer-check-ins": "people",
  "overnight-prospecting": "target",
  "account-news": "eye",
  "manager-one-on-one-prep": "people",
  "companies-to-contact": "sales",
};
const markOf = (t: RoutineTemplate): IconName => MARKS[t.id] ?? "repeat";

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
  const [text, setText] = useState("");
  const said = text.trim();
  const send = (event: FormEvent) => {
    event.preventDefault();
    onSay(said);
    setText("");
  };
  return (
    <div className="flex flex-col gap-3">
      <AskFrame
        onSubmit={send}
        attach={
          <DropdownMenu open={menu} onOpenChange={onMenu}>
            <DropdownMenuTrigger
              aria-label={PAGE_WORDS.templates}
              className={buttonVariants({ variant: "faint", size: "icon" })}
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
        }
      >
        <PromptField
          aria-label={PAGE_WORDS.say}
          placeholder={PAGE_WORDS.sayExample}
          value={text}
          maxLength={6000}
          onChange={(event) => setText(event.target.value)}
          className="flex-1 self-center py-2 text-base leading-6"
        />
        <AskSend ready={said.length > 0} label={PAGE_WORDS.send} rest={false} />
      </AskFrame>
      {templates.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-0.5 text-meta text-ink-3">{PAGE_WORDS.startFrom}</span>
          {templates.slice(0, CHIPS).map((t) => (
            <Button key={t.id} type="button" size="sm" onClick={() => onPick(t)}>
              <Icon name={markOf(t)} size="s" />
              {t.name}
            </Button>
          ))}
          <Button type="button" variant="ghost" size="sm" onClick={() => onMenu(true)}>
            {allOf(templates.length)}
          </Button>
        </div>
      )}
    </div>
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
    <Section
      label={PAGE_WORDS.ideas}
      right={
        <Button type="button" variant="ghost" size="sm" className="ml-auto" onClick={onAll}>
          {allOf(all)}
        </Button>
      }
    >
      <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-2.5 p-0">
        {ideas.slice(0, IDEAS).map((t) => (
          <li key={t.id} className="flex">
            <button
              data-raw="tile"
              type="button"
              {...ROVING_ROW}
              onClick={() => onPick(t)}
              className="flex flex-1 flex-col gap-1.5 rounded-sheet bg-paper-2 px-4 py-3.5 text-left shadow-(--shadow-card) transition-shadow hover:shadow-(--shadow-raise)"
            >
              <span className="flex items-center gap-2">
                <Icon name={markOf(t)} size="s" className="text-ink-3" />
                <span className="text-body font-medium text-ink">{t.name}</span>
              </span>
              <span className="text-meta text-ink-3">{t.description}</span>
              {t.uses && <span className="text-faint text-ink-3">Uses {t.uses}</span>}
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}
