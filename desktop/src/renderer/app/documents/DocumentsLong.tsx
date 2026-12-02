// The Documents list below Today as one long list (`components/long-list.tsx`), drawn only where
// the user looks: Everything's day labels and a kind's one label, each document's row, and what the
// list keeps at its end, spaced as the short list's sections are (the FE pass's look, R101; ported
// at merge B1).
import type { DocSummary, DocumentsList } from "../../api/documents";
import { LongList } from "../../components/long-list";
import { SectionLabel } from "../../components/page";
import { clockOf, shortWhenOf } from "../../lib/time";
import { DocRow, Keeps } from "./doc-rows";
import { type DocTab, dayGroups, groupOf, shownAt } from "./documents-words";

type Part =
  | { kind: "head"; key: string; label: string; first: boolean }
  | { kind: "row"; key: string; doc: DocSummary; when: string; kinds: boolean }
  | { kind: "keeps"; key: string; tab: DocTab };

function partsOf(
  list: DocumentsList,
  earlier: readonly DocSummary[],
  tab: DocTab,
  now: Date,
): Part[] {
  if (tab === "all")
    return [
      ...dayGroups(earlier, list.today).flatMap((group, g): Part[] => [
        {
          kind: "head",
          key: `day:${group.day}`,
          label: group.day === list.today ? "Earlier today" : group.label,
          first: g === 0,
        },
        ...group.docs.map((doc): Part => ({
          kind: "row",
          key: doc.id,
          doc,
          // The time leads; the kind joins the row's own line, so neither wraps.
          when: clockOf(new Date(shownAt(doc))),
          kinds: true,
        })),
      ]),
      { kind: "keeps", key: "keeps", tab },
    ];
  const group = groupOf(earlier, tab);
  return [
    { kind: "head", key: `kind:${tab}`, label: group.label, first: true },
    ...group.docs.map((doc): Part => ({
      kind: "row",
      key: doc.id,
      doc,
      when: shortWhenOf(new Date(doc.at), now),
      kinds: false,
    })),
    { kind: "keeps", key: "keeps", tab },
  ];
}

export function DocumentsLong({
  list,
  earlier,
  tab,
  now,
  onOpen,
}: {
  list: DocumentsList;
  earlier: readonly DocSummary[];
  tab: DocTab;
  now: Date;
  onOpen: (id: string) => void;
}) {
  const draw = (part: Part) => {
    // The short list's gaps: between the page's sections, and under a section's heading.
    if (part.kind === "head")
      return (
        <div className="pt-8 pb-3 max-[760px]:pt-6">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <SectionLabel>{part.label}</SectionLabel>
          </div>
        </div>
      );
    if (part.kind === "keeps")
      return (
        <div className={part.tab === "all" ? "pt-8 max-[760px]:pt-6" : "pt-3"}>
          <Keeps tab={part.tab} text={list.keeps} />
        </div>
      );
    return (
      <ul role="presentation" className="m-0 list-none p-0">
        <DocRow doc={part.doc} when={part.when} onOpen={onOpen} />
      </ul>
    );
  };
  return (
    <LongList
      items={partsOf(list, earlier, tab, now)}
      keyOf={(part) => part.key}
      typeOf={(part) => part.kind}
      isRow={(part) => part.kind === "row"}
      estimate={62}
      draw={draw}
    />
  );
}
