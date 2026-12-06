// Where a routine starts on Routines (the approved design, 2026-12-06): a box to say one, with a +
// key whose menu lists the templates Atlas has and a send key, four Start from chips under it, and
// Ideas that fit your apps. Each opens New routine on its words for Atlas to read: what the user
// typed, or the template's sentence under its own name.
import { type FormEvent, useState } from "react";
import type { Routine, RoutineTemplate } from "../../api/routines";
import { Icon, type IconName } from "../../components/icon";
import { Section } from "../../components/page";
import { Button, buttonVariants } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { ROVING_ROW } from "../../components/use-roving-list";
import { PAGE_WORDS, allOf } from "./routine-words";

/** How many templates stand under the box as chips. */
const CHIPS = 4;
/** How many ideas the page shows before All opens the rest. */
const IDEAS = 4;

/** Each template's mark on the chips and ideas, by its id: the engine sends none. */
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

/** The templates the page offers as ideas: those whose apps are connected, not already one of
 * the user's routines (by name, which a picked template keeps), nor live as Atlas's suggestion,
 * nor done by one of Atlas's own that is on. */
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

/** The box, its + menu and its chips. `menu` is whether the template menu is open, which the
 * ideas' All key opens too. */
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
  // Sent empty, New routine opens on the words the user left there last.
  const send = (event: FormEvent) => {
    event.preventDefault();
    onSay(said);
    setText("");
  };
  return (
    <div className="flex flex-col gap-3">
      <form
        onSubmit={send}
        className="flex min-h-[60px] items-center gap-2 rounded-[16px] bg-paper-2 p-2 shadow-(--shadow-ask)"
      >
        <DropdownMenu open={menu} onOpenChange={onMenu}>
          <DropdownMenuTrigger
            aria-label={PAGE_WORDS.templates}
            className={buttonVariants({ variant: "quiet", size: "icon-lg" })}
          >
            <Icon name="plus" />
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
        <input
          aria-label={PAGE_WORDS.say}
          placeholder={PAGE_WORDS.sayExample}
          value={text}
          maxLength={6000}
          onChange={(event) => setText(event.target.value)}
          className="min-w-0 flex-1 bg-transparent text-row text-ink outline-none placeholder:text-ink-3"
        />
        <Button type="submit" variant="primary" size="icon-lg" aria-label={PAGE_WORDS.send}>
          <Icon name="up" />
        </Button>
      </form>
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

/** Templates that fit, each a tile that opens New routine on it; none drawn when none is left. */
export function Ideas({
  ideas,
  all,
  onPick,
  onAll,
}: {
  ideas: readonly RoutineTemplate[];
  /** How many templates the menu All opens lists. */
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
              className="flex flex-1 flex-col gap-1.5 rounded-[14px] bg-paper-2 px-4 py-3.5 text-left shadow-(--shadow-card) transition-shadow hover:shadow-(--shadow-raise)"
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
