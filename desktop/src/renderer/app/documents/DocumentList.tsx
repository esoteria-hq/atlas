// The Documents list (old Atlas apps/desktop/src/renderer/views/atlas/DocumentsScreen.tsx
// `DocList`): R101, one list of rows. The tabs first (they filter everything, so they sit above
// everything), then Today and Earlier today, then the earlier days (Everything by day, a kind's tab
// as its one group), each a two-line row: the title, then the document's first line in the third
// ink. No row is raised at rest; unread is weight (500 ink against 400 ink-2, as on What Atlas
// did), named `<title>, unread` to a screen reader (R136), which also hears once of each unread one that lands while
// the list is open, and what each list keeps under it.
// More than `LONG_LIST` earlier rows draw only what is in view (DocumentsLong.tsx), in the same look.
import { useEffect, useRef } from "react";
import type { DocSummary, DocumentsList } from "../../api/documents";
import { usePassingStatus } from "../../components/toast";
import { Section, Tabs } from "../../components/page";
import { isLong, KeepsPlace } from "../../components/long-list";
import { clockOf, shortWhenOf } from "../../lib/time";
import { HomeRows } from "../home";
import { DocRow, Keeps } from "./doc-rows";
import { DocumentsLong } from "./DocumentsLong";
import {
  arrivalWords,
  DOC_TABS,
  type DocTab,
  dayGroups,
  groupOf,
  inTab,
  shownAt,
} from "./documents-words";
import { useRovingList } from "../../components/use-roving-list";

/** How many of today's documents lead under Today; the rest of today is Earlier today. */
const TODAY_ROWS = 3;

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
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date();
  // Today's three newest lead; the rest of today and every earlier day are listed below. The tab
  // filters them all.
  const today = list.documents
    .filter((doc) => doc.forDate === list.today && inTab(doc, tab))
    .slice(0, TODAY_ROWS);
  const earlier = list.documents.filter((doc) => !today.includes(doc));
  // A kind with nothing in it hides, except the tab the rep is on.
  const tabs = DOC_TABS.map((t) => ({
    ...t,
    count: list.documents.filter((doc) => inTab(doc, t.key)).length,
  })).filter((t) => t.count > 0 || t.key === tab);
  const {
    ref: rowsRef,
    onKeyDown: onRowKey,
    onFocus: onRowFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true });
  const long = isLong(tab === "all" ? earlier.length : groupOf(earlier, tab).docs.length);
  return (
    <>
      <p className="sr-only" role="status" aria-live="polite">
        {said}
      </p>
      {/* R101: the tabs filter everything, so they sit above everything. */}
      <Tabs tabs={tabs} current={tab} onPick={onTab} label="Kinds of document" />
      {/* One list the arrows walk (R54): Today's rows first, then the rows under every day, one
          Tab stop for them all; ArrowDown from rest enters it. */}
      <div ref={rowsRef} onKeyDown={onRowKey} onFocus={onRowFocus} className="contents">
        <Section label="Today">
          {today.length === 0 ? (
            <p className="m-0 text-faint text-ink-3">Nothing landed today yet.</p>
          ) : (
            <Rows docs={today} when={(doc) => shortWhenOf(new Date(doc.at), now)} onOpen={onOpen} />
          )}
        </Section>
        <KeepsPlace long={long}>
          {long ? (
            <DocumentsLong list={list} earlier={earlier} tab={tab} now={now} onOpen={onOpen} />
          ) : tab === "all" ? (
            <>
              {dayGroups(earlier, list.today).map((group) => (
                <Section
                  key={group.day}
                  label={group.day === list.today ? "Earlier today" : group.label}
                >
                  <Rows
                    docs={group.docs}
                    when={(doc) => clockOf(new Date(shownAt(doc)))}
                    onOpen={onOpen}
                  />
                </Section>
              ))}
              {earlier.length === 0 && (
                <p className="m-0 text-faint text-ink-3">Nothing before today yet.</p>
              )}
              <Keeps tab="all" text={list.keeps} />
            </>
          ) : (
            <KindGroup list={list} earlier={earlier} tab={tab} now={now} onOpen={onOpen} />
          )}
        </KeepsPlace>
      </div>
    </>
  );
}

/** The words for unread documents that landed since the list opened: the ones it opened with are
 * known, so they're never said; each arrival is said once, and its words then go as a toast's do
 * (`usePassingStatus`). */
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

/** The rows of one group (`DocRow`). */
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
    <HomeRows>
      {docs.map((doc) => (
        <DocRow key={doc.id} doc={doc} when={when(doc)} onOpen={onOpen} />
      ))}
    </HomeRows>
  );
}
