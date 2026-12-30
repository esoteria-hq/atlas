// The Documents list below Today as one long list, drawn only where the user looks.
import type { DocSummary, DocumentsList } from "../../api/documents";
import { LongList } from "../../components/long-list";
import { SectionLabel } from "../../components/page";
import { type DayNamed, shortWhenIn } from "../../lib/shelf-days";
import { clockIn } from "../../lib/time";
import { DayHead, DocRow, Keeps } from "./doc-rows";
import { type DocTab, dayGroups, groupOf, shownAt } from "./documents-words";

type Part =
  | {
      kind: "head";
      key: string;
      label: string;
      leaf?: DayNamed["leaf"];
      first: boolean;
    }
  | { kind: "row"; key: string; doc: DocSummary; when: string; kinds: boolean }
  | { kind: "keeps"; key: string; tab: DocTab };

function partsOf(
  list: DocumentsList,
  earlier: readonly DocSummary[],
  tab: DocTab,
  now: number,
  zone: string | undefined,
): Part[] {
  if (tab === "all")
    return [
      ...dayGroups(earlier, list.today).flatMap((group, g): Part[] => [
        {
          kind: "head",
          key: `day:${group.day}`,
          label: group.day === list.today ? "Earlier today" : group.label,
          leaf: group.leaf,
          first: g === 0,
        },
        ...group.docs.map((doc): Part => ({
          kind: "row",
          key: doc.id,
          doc,
          when: clockIn(Date.parse(shownAt(doc)), zone),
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
      when: shortWhenIn(Date.parse(doc.at), now, zone),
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
  zone,
  onOpen,
}: {
  list: DocumentsList;
  earlier: readonly DocSummary[];
  tab: DocTab;
  now: number;
  zone: string | undefined;
  onOpen: (id: string) => void;
}) {
  const draw = (part: Part) => {
    if (part.kind === "head")
      return (
        <div className="pt-8 pb-3 max-[760px]:pt-6">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <SectionLabel>
              {part.leaf ? <DayHead label={part.label} leaf={part.leaf} /> : part.label}
            </SectionLabel>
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
      <ul role="presentation" className="-mx-3 my-0 list-none p-0">
        <DocRow doc={part.doc} when={part.when} onOpen={onOpen} />
      </ul>
    );
  };
  return (
    <LongList
      items={partsOf(list, earlier, tab, now, zone)}
      keyOf={(part) => part.key}
      typeOf={(part) => part.kind}
      isRow={(part) => part.kind === "row"}
      estimate={62}
      draw={draw}
    />
  );
}
