// Needs you's groups as one long list (`components/long-list.tsx`), drawn only where the user
// looks: each group's heading (pinned while its rows scroll under it), the open card, and each
// line as its share of the sheet the lines sit on, so the page looks as the short list does. The
// open card stays drawn wherever the list scrolls, so what the user began in it stays; to a screen
// reader it and the lines are one list of every card.
import type { ReactNode } from "react";
import { type Need, needCounts, type NeedWhen, WHEN_WORDS, WHENS } from "../../api/needs";
import { ListItem, LongList, SheetSlice } from "../../components/long-list";
import { cn } from "../../lib/utils";

/** A group's heading, pinned as its rows scroll under it, so a long group never loses which group
 * it is. */
export function GroupHead({ when, count }: { when: NeedWhen; count: number }) {
  const words = WHEN_WORDS[when];
  return (
    <h2 className="sticky top-0 z-[2] m-0 flex items-baseline gap-2 bg-paper-2 py-2 text-body font-medium text-ink">
      <span>{words.label}</span>
      <span className="font-normal text-ink-3">
        {words.why ? `${words.why} · ` : ""}
        <span className="tabular-nums">{count}</span>
      </span>
    </h2>
  );
}

/** A part of the list: a group's heading, the open card, or a line; `last` ends a group that
 * another follows. */
type Part =
  | { kind: "head"; key: string; when: NeedWhen; count: number }
  | { kind: "open"; key: string; need: Need; last: boolean }
  | { kind: "line"; key: string; need: Need; top: boolean; bottom: boolean; last: boolean };

function partsOf(items: readonly Need[], open: Need | undefined): Part[] {
  const groups = WHENS.map((when) => items.filter((need) => need.when === when)).filter(
    (group) => group.length > 0,
  );
  return groups.flatMap((group, g) => {
    const when = group[0]?.when ?? "now";
    const head: Part = { kind: "head", key: `when:${when}`, when, count: needCounts(group).all };
    const rest = group.map((need, i): Part => {
      const last = g < groups.length - 1 && i === group.length - 1;
      if (need === open) return { kind: "open", key: need.key, need, last };
      const before = group[i - 1];
      const after = group[i + 1];
      return {
        kind: "line",
        key: need.key,
        need,
        top: !before || before === open,
        bottom: !after || after === open,
        last,
      };
    });
    return [head, ...rest];
  });
}

/** The space between groups, as the short list's (`gap-8`, `pb-8` here). */
const GROUP_GAP = 32;

export function NeedsLong({
  items,
  open,
  rowOf,
  opened,
  inView,
}: {
  items: readonly Need[];
  open: Need | undefined;
  rowOf: (need: Need) => ReactNode;
  opened: (need: Need) => ReactNode;
  inView: string | null;
}) {
  const draw = (part: Part) => {
    if (part.kind === "head") return <GroupHead when={part.when} count={part.count} />;
    // The short list's gaps: under a heading and between a sheet and the open card, and between
    // groups.
    if (part.kind === "open")
      return (
        <ul role="presentation" className={cn("m-0 list-none p-0 pt-3", part.last && "pb-8")}>
          <ListItem>{opened(part.need)}</ListItem>
        </ul>
      );
    return (
      <div className={cn(part.top && "pt-3", part.last && "pb-8")}>
        <SheetSlice top={part.top} bottom={part.bottom} rule={!part.top} ring="outer">
          <ul role="presentation" className="m-0 list-none p-0">
            {rowOf(part.need)}
          </ul>
        </SheetSlice>
      </div>
    );
  };
  return (
    <LongList
      items={partsOf(items, open)}
      keyOf={(part) => part.key}
      typeOf={(part) => part.kind}
      isRow={(part) => part.kind !== "head"}
      estimate={62}
      sticky={(part) => part.kind === "head"}
      groupGap={GROUP_GAP}
      draw={draw}
      inView={inView}
      keep={open ? [open.key] : []}
    />
  );
}
