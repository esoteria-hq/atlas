// Memory, the short overview: what Atlas keeps in mind about the user, short on purpose.
import { useId, useState } from "react";
import { type MemoryPointItem, type PointKind, useMemoryOverview } from "../../api/memory";
import { useReferences } from "../../api/references";
import { Icon, type IconName } from "../../components/icon";
import { Page, SectionLabel, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { SearchField } from "../../components/ui/search-field";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { useNow } from "../../lib/use-now";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { Answers } from "../page-ask/PageAnswers";
import { memoryAsk } from "../page-ask/page-asks";
import { usePageAsk } from "../page-ask/use-page-ask";
import { FoldRow } from "../home";
import { DontRelearn, FORGETTABLE, ForgetLine } from "./ForgetLine";
import { LineEditor } from "./MemoryEditors";
import { MemoryImportDrawer } from "./MemoryImportDrawer";
import { ReferencesSection } from "./ReferencesSection";
import { isQuestion, TextKey, useKeptWords } from "./memory-parts";
import { useMemoryQuestion } from "./use-memory-ask";
import { citeOf } from "./memory-words";
import { type Removed, useOverviewChanges } from "./use-overview-changes";

const GROUPS = [
  ["you", "You and how you work"],
  ["remembered", "What Atlas remembers"],
  ["briefs", "Your briefs"],
] as const;
type Group = (typeof GROUPS)[number][0];
type KeptIn = Exclude<Group, "briefs">;

const KIND: Record<PointKind, { label: string; icon: IconName; max: number }> = {
  about: { label: "About you", icon: "people", max: 1200 },
  context: { label: "Context", icon: "book", max: 400 },
  preference: { label: "Preference", icon: "chat", max: 400 },
  style: { label: "Your voice", icon: "mail", max: 400 },
  business: { label: "Fact", icon: "layers", max: 1200 },
  selling: { label: "Selling preference", icon: "target", max: 600 },
  brief_note: { label: "Brief note", icon: "doc", max: 1000 },
  brief_meetings: { label: "Which meetings get a brief", icon: "cal", max: 0 },
};
const labelOf = (p: MemoryPointItem) => KIND[p.kind].label;

const HOLDS: Record<Group, string> = {
  you: "Tell Atlas something about you or how you like things done.",
  remembered: "Facts about your work and life will appear here as Atlas learns them.",
  briefs:
    "Ask Atlas in chat which meetings get a brief, like “skip my internal meetings”, and it shows here.",
};

const SHORT = 6;
const WEEK_MS = 7 * 86_400_000;

function preview(list: readonly MemoryPointItem[]): MemoryPointItem[] {
  const kinds = new Map<PointKind, MemoryPointItem[]>();
  for (const p of list) kinds.set(p.kind, [...(kinds.get(p.kind) ?? []), p]);
  const out: MemoryPointItem[] = [];
  for (let i = 0; out.length < Math.min(SHORT, list.length); i++) {
    for (const bucket of kinds.values()) {
      const p = bucket[i];
      if (p && out.length < SHORT) out.push(p);
    }
  }
  return out;
}

const FILTER_SHORT: Record<Group, string> = {
  you: "About you",
  remembered: "Remembered",
  briefs: "Briefs",
};

export function MemoryOverview() {
  const read = useMemoryOverview();
  const refs = useReferences();
  const navigator = useNavigator();
  const offline = useOffline();
  const changes = useOverviewChanges();
  const [find, setFind] = useState("");
  const [filter, setFilter] = useState<Group | "references" | "all">("all");
  const [importing, setImporting] = useState(false);
  const points = read.data?.points ?? [];
  const references = refs.data ?? [];
  const spec = memoryAsk({
    section: "Memory",
    counts: GROUPS.map(
      ([g, label]) => [label, points.filter((p) => p.group === g).length] as const,
    ),
    week: [],
  });
  const asking = usePageAsk(spec.page);
  const question = useMemoryQuestion(asking);
  const notice = "m-0 text-ink-3";
  const nothing =
    !!read.data && points.length === 0 && changes.gone.length === 0 && references.length === 0;
  const visibleGroups =
    filter === "all"
      ? GROUPS
      : filter === "references"
        ? []
        : GROUPS.filter(([group]) => group === filter);
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({
    fromRest: true,
  });
  return (
    <Page
      title="What Atlas knows"
      measure="wide"
      right={
        <div className="flex items-center gap-1.5">
          <Button
            variant="ghost"
            size="sm"
            disabled={offline || changes.edit !== null}
            onClick={() => setImporting(true)}
          >
            Import memory
          </Button>
          {!nothing && (
            <Button
              variant="ghost"
              size="sm"
              disabled={changes.edit !== null}
              onClick={() => navigator.go("memory", { tab: "you" })}
            >
              Everything Atlas knows
              <Icon name="chev" size="xs" />
            </Button>
          )}
        </div>
      }
    >
      {importing && <MemoryImportDrawer onClose={() => setImporting(false)} />}
      {asking.asks.length > 0 && (
        <Answers
          asks={asking.asks}
          source={spec.source}
          session={asking.session}
          title={spec.page.title}
        />
      )}
      <p className="sr-only" role="status" aria-live="polite">
        {changes.said}
      </p>
      {offline && (
        <p role="status" className={notice}>
          Atlas hasn't answered yet. Editing waits until it reconnects.
        </p>
      )}
      {read.isError && (
        <p role="alert" className={notice}>
          Atlas couldn't read Memory.{" "}
          <TextKey onClick={() => void read.refetch()}>Try again</TextKey>
        </p>
      )}
      {!read.isError && !!read.data?.unavailable.length && (
        <p role="alert" className={notice}>
          Couldn't read {read.data.unavailable.join(", ")}. These sections may be incomplete.{" "}
          <TextKey onClick={() => void read.refetch()}>Try again</TextKey>
        </p>
      )}
      {changes.error && (
        <p role="alert" className={notice}>
          {changes.error}
        </p>
      )}
      <RememberBox changes={changes} onAsk={question} />
      {nothing && (
        <p className="m-0 text-row text-ink-2">Atlas hasn&apos;t learned anything yet.</p>
      )}
      {(points.length > 0 || references.length > 0) && (
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div role="tablist" aria-label="Filter memories" className="flex flex-wrap gap-1.5">
            <FilterPill
              active={filter === "all"}
              label="All"
              count={points.length + references.length}
              onClick={() => setFilter("all")}
            />
            {GROUPS.map(([group]) => {
              const count = points.filter((p) => p.group === group).length;
              if (count === 0) return null;
              return (
                <FilterPill
                  key={group}
                  active={filter === group}
                  label={FILTER_SHORT[group]}
                  count={count}
                  onClick={() => setFilter(group)}
                />
              );
            })}
            {references.length > 0 && (
              <FilterPill
                active={filter === "references"}
                label="References"
                count={references.length}
                onClick={() => setFilter("references")}
              />
            )}
          </div>
          <fieldset
            disabled={changes.edit !== null}
            className="m-0 min-w-[180px] flex-1 max-w-[260px] border-0 p-0"
          >
            <SearchField
              label="Find a memory"
              placeholder="Find a memory"
              value={find}
              search={false}
              onValue={setFind}
            />
          </fieldset>
        </div>
      )}
      {changes.edit && !points.some((p) => p.id === changes.edit?.point.id) && (
        <Detached changes={changes} />
      )}
      <div ref={walkRef} onKeyDown={walkKeys} onFocus={walkFocus} className="flex flex-col gap-6">
        {visibleGroups.map(([group, label]) => (
          <Panel
            key={group}
            label={label}
            group={group}
            points={points}
            find={find}
            loading={read.isPending}
            read={!!read.data}
            changes={changes}
          />
        ))}
        {(filter === "all" || filter === "references") && (
          <ReferencesSection
            references={references}
            find={find}
            loading={refs.isPending}
            disabled={changes.edit !== null}
          />
        )}
        <DontRelearn />
      </div>
    </Page>
  );
}

function FilterPill({
  active,
  label,
  count,
  onClick,
}: {
  active: boolean;
  label: string;
  count: number;
  onClick: () => void;
}) {
  return (
    <button
      data-raw="tab"
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-faint font-medium transition-colors",
        active
          ? "bg-ink text-paper-2"
          : "bg-paper-2 text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:text-ink",
      )}
    >
      <span>{label}</span>
      <span className={cn("tabular-nums", active ? "text-paper-2/70" : "text-ink-3")}>{count}</span>
    </button>
  );
}

function QuietRow({
  onClick,
  disabled,
  expanded,
  children,
}: {
  onClick: () => void;
  disabled?: boolean;
  expanded?: boolean;
  children: string;
}) {
  return (
    <ul className="m-0 list-none p-0">
      <FoldRow
        words={children}
        {...(disabled !== undefined ? { disabled } : {})}
        {...(expanded !== undefined ? { expanded } : {})}
        indent={false}
        onOpen={onClick}
      />
    </ul>
  );
}

function Panel({
  label,
  group,
  points,
  find,
  loading,
  read,
  changes,
}: {
  label: string;
  group: Group;
  points: readonly MemoryPointItem[];
  find: string;
  loading: boolean;
  read: boolean;
  changes: ReturnType<typeof useOverviewChanges>;
}) {
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const finding = find.trim().toLowerCase();
  const list = points.filter(
    (p) => p.group === group && `${p.shown} ${labelOf(p)}`.toLowerCase().includes(finding),
  );
  const shown = all || finding ? list : preview(list);
  const holds = useId();
  const gone = changes.gone.some((g) => g.point.group === group);
  if (read && !loading && !gone && !points.some((p) => p.group === group)) return null;
  return (
    <section aria-label={label} aria-describedby={holds} className="flex flex-col gap-3">
      <SectionLabel>
        <span title={HOLDS[group]}>{label}</span>
      </SectionLabel>
      <span id={holds} hidden>
        {HOLDS[group]}
      </span>
      {loading ? (
        <Skeleton />
      ) : (
        <>
          {(shown.length > 0 || changes.gone.some((g) => g.point.group === group)) && (
            <ul className="m-0 flex list-none flex-col overflow-hidden rounded-[14px] bg-paper-2 p-0 shadow-(--shadow-card)">
              {shown.map((p) => (
                <PointRow
                  key={p.id}
                  point={p}
                  section={label}
                  open={open === p.id}
                  onOpen={(on) => setOpen(on ? p.id : null)}
                  changes={changes}
                />
              ))}
              {changes.gone
                .filter((g) => g.point.group === group)
                .map((g) => (
                  <GoneRow key={`gone-${g.point.id}`} forgotten={g} changes={changes} />
                ))}
            </ul>
          )}
          {!list.length && read && (
            <p className="m-0 text-ink-3">
              {finding ? "No matching memories here." : "Nothing yet."}
            </p>
          )}
          {list.length > SHORT && !finding && (
            <div>
              <QuietRow
                disabled={changes.edit !== null}
                expanded={all}
                onClick={() => setAll(!all)}
              >
                {all ? "Show less" : `Show all ${list.length}`}
              </QuietRow>
            </div>
          )}
        </>
      )}
    </section>
  );
}

const ROW = cn(
  "group/point relative [&+li>div]:border-t",
  "[:root[data-keyboard]_&:has([data-roving]:focus-visible)]:z-[1] [:root[data-keyboard]_&:has([data-roving]:focus-visible)]:bg-paper",
);
const ROW_INNER = "border-hair-2 px-4 py-3";

function PointRow({
  point,
  section,
  open,
  onOpen,
  changes,
}: {
  point: MemoryPointItem;
  section: string;
  open: boolean;
  onOpen: (on: boolean) => void;
  changes: ReturnType<typeof useOverviewChanges>;
}) {
  const now = useNow(60_000);
  const offline = useOffline();
  const at = point.at ? Date.parse(point.at) : null;
  const fresh = at !== null && at <= now && at >= now - WEEK_MS;
  const cite = citeOf(point.source, point.at, new Date(now));
  const editing = changes.edit?.point.id === point.id;
  const resting = changes.busy || offline || changes.edit !== null;
  return (
    <li className={ROW}>
      <div
        className={cn(
          ROW_INNER,
          "grid grid-cols-[minmax(0,1fr)_auto] items-start gap-3 max-[650px]:grid-cols-[minmax(0,1fr)]",
        )}
      >
        <div className="min-w-0">
          <button
            type="button"
            aria-expanded={open || editing}
            onClick={() => {
              if (point.kind !== "brief_meetings" && !resting && !editing) {
                onOpen(true);
                changes.open(point);
              } else {
                onOpen(!open);
              }
            }}
            {...ROVING_ROW}
            className="w-full rounded-[6px] text-left leading-[1.55] outline-offset-4 [overflow-wrap:anywhere]"
          >
            {point.shown}
            {fresh && <span className="sr-only"> (new this week)</span>}
          </button>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-faint text-ink-3">
            {[
              labelOf(point) !== section ? <span key="kind">{labelOf(point)}</span> : null,
              cite ? (
                <cite key="cite" className="not-italic">
                  {cite}
                </cite>
              ) : null,
              fresh ? (
                <span
                  key="new"
                  className="rounded-full bg-paper px-1.5 py-0.5 text-[11px] font-medium text-ink"
                >
                  New this week
                </span>
              ) : null,
            ]
              .filter(Boolean)
              .flatMap((part, i) =>
                i === 0
                  ? [part]
                  : [
                      <span key={`dot${i}`} aria-hidden="true">
                        ·
                      </span>,
                      part,
                    ],
              )}
          </div>
          {editing && changes.edit && (
            <LineEditor
              label={labelOf(point)}
              text={changes.edit.text}
              onText={changes.setText}
              maxLength={KIND[point.kind].max}
              busy={changes.busy}
              onSave={() => void changes.save()}
              onCancel={changes.cancel}
            />
          )}
        </div>
        <div className="flex gap-1 opacity-0 transition-opacity duration-150 group-focus-within/point:opacity-100 group-hover/point:opacity-100 has-[[role=group]]:opacity-100 max-[650px]:opacity-100">
          {point.kind !== "brief_meetings" && (
            <Button
              variant="ghost"
              size="sm"
              aria-label={`Edit: ${point.shown}`}
              disabled={resting}
              onClick={() => {
                onOpen(true);
                changes.open(point);
              }}
            >
              Edit
            </Button>
          )}
          <Button
            variant="decline"
            size="sm"
            aria-label={`Remove: ${point.shown}`}
            disabled={resting}
            onClick={() => void changes.remove(point)}
          >
            Remove
          </Button>
          {FORGETTABLE.has(point.kind) && <ForgetLine line={point} disabled={resting} />}
        </div>
      </div>
    </li>
  );
}

function GoneRow({
  forgotten,
  changes,
}: {
  forgotten: Removed;
  changes: ReturnType<typeof useOverviewChanges>;
}) {
  const offline = useOffline();
  return (
    <li className={ROW}>
      <div className={cn(ROW_INNER, "flex justify-between gap-4 text-ink-3")}>
        <s>{forgotten.point.shown}</s>
        <TextKey disabled={changes.busy || offline} onClick={() => void changes.undo(forgotten)}>
          Undo
        </TextKey>
      </div>
    </li>
  );
}

function RememberBox({
  changes,
  onAsk,
}: {
  changes: ReturnType<typeof useOverviewChanges>;
  onAsk: (question: string) => boolean;
}) {
  const offline = useOffline();
  const [text, setText] = useKeptWords("remember");
  const [where, setWhere] = useState<KeptIn>("you");
  const add = async () => {
    const words = text.trim();
    if (!words || changes.busy || offline) return;
    if (isQuestion(words) ? onAsk(words) : await changes.remember(where, words)) setText("");
  };
  const typed = text.trim() !== "";
  const kept = GROUPS.find(([g]) => g === where)?.[1] ?? "";
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void add();
      }}
      className="flex min-h-[64px] items-center gap-2 rounded-[16px] bg-paper-2 py-2 pr-3 pl-4 shadow-(--shadow-ask) transition-shadow duration-200 max-[650px]:flex-wrap field-raise"
    >
      <input
        data-page-act=""
        aria-label="Tell Atlas something to remember"
        placeholder="Tell Atlas something to remember"
        value={text}
        maxLength={where === "you" ? 400 : 600}
        onChange={(event) => setText(event.target.value)}
        className="min-w-0 flex-1 bg-transparent text-row outline-none placeholder:text-ink-3"
      />
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={changes.busy}
            aria-label={`Keep in: ${kept}`}
          >
            {kept}
            <Icon name="down" size="xs" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent aria-label="Keep in" align="end">
          {GROUPS.filter(([g]) => g !== "briefs").map(([g, label]) => (
            <DropdownMenuItem
              key={g}
              aria-current={g === where || undefined}
              onSelect={() => {
                if (g === "you" || g === "remembered") setWhere(g);
              }}
              className="h-[30px]"
            >
              {label}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      <Button
        keepWidth
        type="submit"
        variant={typed ? "primary" : "ghost"}
        size="sm"
        disabled={changes.busy || offline || !typed}
      >
        {changes.busy ? "Saving…" : "Remember"}
      </Button>
    </form>
  );
}

function Detached({ changes }: { changes: ReturnType<typeof useOverviewChanges> }) {
  const edit = changes.edit;
  if (!edit) return null;
  return (
    <div className="rounded-paper-2 bg-paper-2 px-5 py-4 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <p className="m-0">Finish updating this memory</p>
      <LineEditor
        label={labelOf(edit.point)}
        text={edit.text}
        onText={changes.setText}
        busy={changes.busy}
        onSave={() => void changes.save()}
        onCancel={changes.cancel}
      />
    </div>
  );
}
