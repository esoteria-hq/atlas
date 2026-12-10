// The Documents list: kind tabs, inline filter, Today, and earlier days in elevated cards.
import { useEffect, useRef, useState } from "react";
import type { DocSummary, DocumentsList } from "../../api/documents";
import { Icon } from "../../components/icon";
import { usePassingStatus } from "../../components/toast";
import { Section, Tabs } from "../../components/page";
import { isLong, KeepsPlace } from "../../components/long-list";
import { clockOf, shortWhenOf } from "../../lib/time";
import { useMinute } from "../../lib/use-now";
import { HomeRows } from "../home";
import { DocRow, Keeps } from "./doc-rows";
import { DocumentsLong } from "./DocumentsLong";
import {
  arrivalWords,
  DOC_TABS,
  type DocTab,
  dayGroups,
  groupOf,
  headingOf,
  inTab,
  shownAt,
  topLine,
} from "./documents-words";
import { useRovingList } from "../../components/use-roving-list";

function matchesFilter(doc: DocSummary, needle: string): boolean {
  if (!needle) return true;
  const hay = [headingOf(doc), doc.title, doc.line, doc.origin?.from, topLine(doc)]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
  return hay.includes(needle);
}

export function DocumentList({
  list,
  tab,
  onTab,
  onOpen,
}: {
  list: DocumentsList;
  tab: DocTab;
  onTab: (tab: DocTab) => void;
  onOpen: (id: string) => void;
}) {
  const said = useArrivals(list.documents);
  const now = useMinute();
  const [filter, setFilter] = useState("");
  const needle = filter.trim().toLowerCase();
  const matched = needle
    ? list.documents.filter((doc) => matchesFilter(doc, needle))
    : list.documents;
  const today = matched.filter((doc) => doc.forDate === list.today && inTab(doc, tab));
  const earlier = matched.filter((doc) => doc.forDate !== list.today);
  const tabs = DOC_TABS.map((t) => ({
    ...t,
    count: list.documents.filter((doc) => inTab(doc, t.key)).length,
  })).filter((t) => t.count > 0 || t.key === tab);
  const {
    ref: rowsRef,
    onKeyDown: onRowKey,
    onFocus: onRowFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true });
  const long =
    !needle && isLong(tab === "all" ? earlier.length : groupOf(earlier, tab).docs.length);
  const filteredEmpty =
    needle.length > 0 &&
    today.length === 0 &&
    (tab === "all" ? earlier.length === 0 : groupOf(earlier, tab).docs.length === 0);

  return (
    <>
      <p className="sr-only" role="status" aria-live="polite">
        {said}
      </p>
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <Tabs tabs={tabs} current={tab} onPick={onTab} label="Kinds of document" />
        <label className="flex h-8 w-52 max-w-full items-center gap-2 rounded-[10px] border border-hair-2 bg-paper-2 px-2.5 text-meta text-ink transition-colors focus-within:border-ink/30">
          <Icon name="search" size="xs" className="flex-none text-ink-3" />
          <input
            type="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            placeholder="Filter documents"
            aria-label="Filter documents"
            className="min-w-0 flex-1 border-0 bg-transparent text-meta text-ink outline-none placeholder:text-ink-3"
          />
          {filter && (
            <button
              type="button"
              data-raw="chip"
              aria-label="Clear filter"
              onClick={() => setFilter("")}
              className="grid size-4 flex-none place-items-center rounded-full text-ink-3 hover:bg-paper-3 hover:text-ink"
            >
              <Icon name="x" size="xs" />
            </button>
          )}
        </label>
      </div>
      <div ref={rowsRef} onKeyDown={onRowKey} onFocus={onRowFocus} className="contents">
        {filteredEmpty ? (
          <p className="m-0 py-6 text-faint text-ink-3">No documents match “{filter.trim()}”.</p>
        ) : (
          <>
            <Section label="Today">
              {today.length === 0 ? (
                <p className="m-0 text-faint text-ink-3">Nothing landed today yet.</p>
              ) : (
                <Rows
                  docs={today}
                  when={(doc) => shortWhenOf(new Date(doc.at), now)}
                  onOpen={onOpen}
                />
              )}
            </Section>
            <KeepsPlace long={long}>
              {long ? (
                <DocumentsLong list={list} earlier={earlier} tab={tab} now={now} onOpen={onOpen} />
              ) : tab === "all" ? (
                <>
                  {dayGroups(earlier, list.today).map((group) => (
                    <Section key={group.day} label={group.label}>
                      <Rows
                        docs={group.docs}
                        when={(doc) => clockOf(new Date(shownAt(doc)))}
                        onOpen={onOpen}
                      />
                    </Section>
                  ))}
                  {earlier.length === 0 && !needle && (
                    <p className="m-0 text-faint text-ink-3">Nothing before today yet.</p>
                  )}
                  <Keeps tab="all" text={list.keeps} />
                </>
              ) : (
                <KindGroup list={list} earlier={earlier} tab={tab} now={now} onOpen={onOpen} />
              )}
            </KeepsPlace>
          </>
        )}
      </div>
    </>
  );
}

function useArrivals(documents: readonly DocSummary[]): string {
  const known = useRef<ReadonlySet<string>>(new Set(documents.map((doc) => doc.id)));
  const [said, say] = usePassingStatus();
  useEffect(() => {
    const arrived = documents.filter((doc) => !known.current.has(doc.id));
    if (arrived.length === 0) return;
    known.current = new Set([...known.current, ...arrived.map((doc) => doc.id)]);
    const unread = arrived.filter((doc) => doc.readAt === null);
    if (unread.length > 0) say(arrivalWords(unread));
  }, [documents, say]);
  return said;
}

function KindGroup({
  list,
  earlier,
  tab,
  now,
  onOpen,
}: {
  list: DocumentsList;
  earlier: readonly DocSummary[];
  tab: Exclude<DocTab, "all">;
  now: Date;
  onOpen: (id: string) => void;
}) {
  const group = groupOf(earlier, tab);
  return (
    <Section label={group.label}>
      {group.docs.length === 0 ? (
        <p className="m-0 text-faint text-ink-3">
          {list.documents.some((doc) => inTab(doc, tab)) ? "Only today's so far." : "None yet."}
        </p>
      ) : (
        <Rows
          docs={group.docs}
          when={(doc) => shortWhenOf(new Date(doc.at), now)}
          onOpen={onOpen}
        />
      )}
      <Keeps tab={tab} text={list.keeps} />
    </Section>
  );
}

function Rows({
  docs,
  when,
  onOpen,
}: {
  docs: readonly DocSummary[];
  when: (doc: DocSummary) => string;
  onOpen: (id: string) => void;
}) {
  return (
    <div className="overflow-hidden rounded-[14px] border border-hair-2 bg-paper-2 shadow-(--shadow-card)">
      <HomeRows>
        {docs.map((doc) => (
          <DocRow key={doc.id} doc={doc} when={when(doc)} onOpen={onOpen} />
        ))}
      </HomeRows>
    </div>
  );
}
