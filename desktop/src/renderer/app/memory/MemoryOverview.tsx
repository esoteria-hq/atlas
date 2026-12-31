// Memory, the short overview: what Atlas keeps in mind about the user, its parts side by side as
// leaves on a lane, and the page's box, whose words show in the leaf that will keep them.
import { type ReactNode, useRef, useState } from "react";
import { type MemoryPointItem, useMemoryOverview } from "../../api/memory";
import { useReferences } from "../../api/references";
import { Icon } from "../../components/icon";
import { AtlasOut, useUnanswered } from "../../components/atlas-out";
import { Page, ReadFailed, Skeleton, Tabs } from "../../components/page";
import { Plate } from "../../components/plate";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { AskFloat, SayOpen } from "../../components/ask-float";
import { openBox } from "../../store/atlas-box";
import { useRovingList } from "../../components/use-roving-list";
import { Walk, WalkGroup } from "../../components/walk";
import { usePacked } from "../../lib/use-packed";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { Answers } from "../page-ask/PageAnswers";
import { memoryAsk } from "../page-ask/page-asks";
import { usePageAsk } from "../page-ask/use-page-ask";
import { DontRelearn } from "./ForgetLine";
import { LineEditor } from "./MemoryEditors";
import { MemoryImportModal } from "./MemoryImportModal";
import { MemoryLeaf } from "./MemoryLeaf";
import { ReferencesSection } from "./ReferencesSection";
import { RememberBox } from "./RememberBox";
import { ADDABLE, type Addable, GROUPS, type Group, KINDS, oneOf } from "./memory-kinds";
import { isQuestion, TextKey, useKeptWords } from "./memory-parts";
import { useMemoryQuestion } from "./use-memory-ask";
import { useOverviewChanges } from "./use-overview-changes";
import "./memory.css";

type Changes = ReturnType<typeof useOverviewChanges>;
const NOTICE = "m-0 text-meta text-ink-3";

export function MemoryOverview() {
  const read = useMemoryOverview();
  const refs = useReferences();
  const out = useUnanswered([read]);
  const navigator = useNavigator();
  const offline = useOffline();
  const changes = useOverviewChanges();
  const [find, setFind] = useState("");
  const [filter, setFilter] = useState<Group | "references" | "all">("all");
  const [importing, setImporting] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const [text, setText] = useKeptWords("remember");
  const [first = null] = ADDABLE;
  const [picked, setInto] = useState<Addable | null>(first);
  const points = read.data?.points ?? [];
  const references = refs.data ?? [];
  const spec = memoryAsk({
    section: "Memory",
    counts: GROUPS.map(
      ({ key, name }) => [name, points.filter((p) => p.group === key).length] as const,
    ),
    week: [],
  });
  const asking = usePageAsk(spec.page);
  const question = useMemoryQuestion(asking);
  const nothing =
    !!read.data && points.length === 0 && changes.gone.length === 0 && references.length === 0;
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true, inPageOrder: true });
  if (!picked) return null;
  const into = picked;
  const keepIn = (one: Addable) => {
    setInto(one);
    // Words on their way must be seen where they will be kept.
    if (filter !== "all" && filter !== one.group) setFilter("all");
    openBox();
    field.current?.focus();
  };
  const keep = async () => {
    const words = text.trim();
    if (!words || changes.busy || offline) return;
    if (isQuestion(words) ? question(words) : await changes.remember(into.file, words)) setText("");
  };
  const words = text.trim();
  const coming = words && !isQuestion(words) ? words : null;
  const looking = find.trim().toLowerCase();
  const found = points.filter(
    (p) => !looking || `${p.shown} ${oneOf(p)}`.toLowerCase().includes(looking),
  );
  const groups = GROUPS.filter(({ key }) => filter === "all" || filter === key);
  // An edit under way is never lost to a tab that doesn't list what it is of.
  const editShown =
    !read.isPending &&
    found.some((p) => p.id === changes.edit?.point.id && groups.some(({ key }) => key === p.group));
  const none = !!looking && found.length === 0 && filter !== "references";
  return (
    <Page
      title="What Atlas knows"
      about={nothing ? "Atlas hasn't learned anything yet." : undefined}
      measure="walk"
      className="memory-page"
      right={
        <>
          <Button
            size="sm"
            variant="quiet"
            disabled={offline || changes.edit !== null}
            onClick={() => setImporting(true)}
          >
            Import memory
          </Button>
          {!nothing && (
            <Button
              variant="quiet"
              size="sm"
              disabled={changes.edit !== null}
              onClick={() => navigator.go("memory", { tab: "you" })}
            >
              Everything Atlas knows
              <Icon name="chev" size="xs" />
            </Button>
          )}
        </>
      }
    >
      {importing && <MemoryImportModal onClose={() => setImporting(false)} />}
      <p className="sr-only" role="status" aria-live="polite">
        {changes.said}
      </p>
      <Notices read={read} changes={changes} />
      {asking.asks.length > 0 && (
        <Answers
          asks={asking.asks}
          source={spec.source}
          session={asking.session}
          title={spec.page.title}
        />
      )}
      {(points.length > 0 || references.length > 0) && (
        <div className="flex items-center justify-between gap-3">
          <Tabs
            label="Filter memories"
            fold={false}
            current={filter}
            onPick={setFilter}
            tabs={[
              { key: "all" as const, label: "All", count: points.length + references.length },
              ...GROUPS.map(({ key, short }) => ({
                key,
                label: short,
                count: points.filter((p) => p.group === key).length,
              })),
              { key: "references" as const, label: "References", count: references.length },
            ].filter((tab) => tab.key === "all" || tab.count > 0)}
          />
          <fieldset
            disabled={changes.edit !== null}
            className="m-0 w-[200px] flex-none border-0 p-0"
          >
            <SearchField
              label="Find a memory"
              placeholder="Find"
              value={find}
              search={false}
              onValue={setFind}
            />
          </fieldset>
        </div>
      )}
      {changes.edit && !editShown && <Detached changes={changes} />}
      {out ? (
        <AtlasOut />
      ) : read.isPending ? (
        <Skeleton />
      ) : !read.data ? null : (
        <Walk label="What Atlas knows, part by part" className="memory-walk">
          <div ref={walkRef} onKeyDown={walkKeys} onFocus={walkFocus} className="contents">
            <Row>
              {nothing && <Starts into={into} coming={coming} changes={changes} onPick={keepIn} />}
              {none && (
                <p className="m-0 w-[300px] pt-11 text-body text-ink-3">
                  No memory says “<bdi>{find.trim()}</bdi>”.
                </p>
              )}
              {!nothing &&
                groups.map(({ key, name }) => (
                  <GroupLeaves
                    key={key}
                    group={key}
                    name={name}
                    points={found}
                    find={looking}
                    changes={changes}
                    coming={coming && into.group === key ? { into, words: coming } : null}
                    choosing={coming !== null}
                    onAdd={keepIn}
                  />
                ))}
              {(filter === "all" || filter === "references") && (
                <div data-unpacked="" className="flex min-h-0">
                  <ReferencesSection
                    references={references}
                    find={find}
                    loading={refs.isPending}
                    disabled={changes.edit !== null}
                  />
                </div>
              )}
              {filter === "all" && !looking && (
                <div data-unpacked="" className="flex min-h-0 empty:hidden">
                  <DontRelearn onLane />
                </div>
              )}
            </Row>
          </div>
        </Walk>
      )}
      <AskFloat drafted={text.trim().length > 0} says={<SayOpen words="Remember something" />}>
        <RememberBox
          field={field}
          text={text}
          onText={setText}
          into={into}
          onInto={keepIn}
          busy={changes.busy}
          onKeep={() => void keep()}
        />
      </AskFloat>
    </Page>
  );
}

/** The lane's groups, their leaves packed as tall as their lines. */
function Row({ children }: { children: ReactNode }) {
  const row = useRef<HTMLDivElement>(null);
  usePacked(row);
  return (
    <div ref={row} className="flex min-h-0 gap-10">
      {children}
    </div>
  );
}

function Notices({
  read,
  changes,
}: {
  read: ReturnType<typeof useMemoryOverview>;
  changes: Changes;
}) {
  const again = <TextKey onClick={() => void read.refetch()}>Try again</TextKey>;
  return (
    <>
      {read.isError && (
        <ReadFailed
          what="Memory"
          busy={read.isFetching}
          refresh={!!read.data}
          onRetry={() => void read.refetch()}
        />
      )}
      {!read.isError && !!read.data?.unavailable.length && (
        <p role="alert" className={NOTICE}>
          Couldn't read {read.data.unavailable.join(", ")}. These sections may be incomplete.{" "}
          {again}
        </p>
      )}
      {changes.error && (
        <p role="alert" className={NOTICE}>
          {changes.error}
        </p>
      )}
    </>
  );
}

/** The leaves of one group that hold something, or are about to. */
function GroupLeaves({
  group,
  name,
  points,
  find,
  changes,
  coming,
  choosing,
  onAdd,
}: {
  group: Group;
  name: string;
  points: readonly MemoryPointItem[];
  find: string;
  changes: Changes;
  coming: { into: Addable; words: string } | null;
  choosing: boolean;
  onAdd: (one: Addable) => void;
}) {
  const navigator = useNavigator();
  const leaves = KINDS.filter((one) => one.group === group)
    .map((one) => ({
      one,
      lines: points.filter((p) => p.kind === one.kind),
      words: coming?.into.kind === one.kind ? coming.words : null,
    }))
    .filter(
      ({ one, lines, words }) =>
        lines.length > 0 ||
        words !== null ||
        changes.gone.some((gone) => gone.point.kind === one.kind),
    );
  if (leaves.length === 0) return null;
  return (
    <WalkGroup name={name}>
      <div data-packed="" className="packed">
        {leaves.map(({ one, lines, words }) => {
          const add = ADDABLE.find((each) => each.kind === one.kind);
          const { section } = one;
          return (
            <MemoryLeaf
              key={one.kind}
              kind={one}
              points={lines}
              find={find}
              changes={changes}
              coming={words}
              choosing={choosing}
              onAdd={add ? () => onAdd(add) : null}
              onAll={section ? () => navigator.go("memory", { tab: section }) : null}
            />
          );
        })}
      </div>
    </WalkGroup>
  );
}

/** Nothing is known yet: the parts there could be, each a way to start. */
function Starts({
  into,
  coming,
  changes,
  onPick,
}: {
  into: Addable;
  coming: string | null;
  changes: Changes;
  onPick: (one: Addable) => void;
}) {
  return (
    <WalkGroup name="Start with" className="memory-starts">
      {ADDABLE.map((one) =>
        coming !== null && one.kind === into.kind ? (
          <MemoryLeaf
            key={one.kind}
            kind={one}
            points={[]}
            find=""
            changes={changes}
            coming={coming}
            choosing
            onAdd={null}
            onAll={null}
          />
        ) : (
          <button
            key={one.kind}
            type="button"
            data-raw="tile"
            data-walk-item=""
            data-walk-name={one.name}
            onClick={() => onPick(one)}
            className="leaf memory-start"
          >
            <span className="flex items-center gap-2.5 text-body font-medium text-ink">
              <Plate icon={one.icon} />
              {one.name}
            </span>
            <span className="text-body leading-[1.45] text-ink-3">“{one.like}”</span>
          </button>
        ),
      )}
    </WalkGroup>
  );
}

function Detached({ changes }: { changes: Changes }) {
  const edit = changes.edit;
  if (!edit) return null;
  return (
    <div className="rounded-paper-2 bg-paper-2 px-5 py-4 shadow-(--shadow-card)">
      <p className="m-0 text-body">Finish updating this memory</p>
      <LineEditor
        label={oneOf(edit.point)}
        text={edit.text}
        onText={changes.setText}
        busy={changes.busy}
        onSave={() => void changes.save()}
        onCancel={changes.cancel}
      />
    </div>
  );
}
