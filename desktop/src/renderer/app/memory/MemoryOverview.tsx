// Memory, the short overview (old Atlas apps/desktop/src/renderer/views/atlas/MemoryOverview.tsx;
// old Atlas ADR-2098): what Atlas keeps in mind about the user, short on purpose. Three panels, You
// and how you work, What Atlas remembers and Your briefs (which meetings get one, and any brief note kept
// before a lasting change became the user's own skill),
// each a few lines from across where they're kept (Show all for the rest); a line pressed says where it came from; Edit and Remove on each, Undo in its place, and Forget
// on a line of the memory files (everywhere, keeping a "don't relearn" marker, listed at the end). Find
// looks through both. A box at the end keeps a new line in either; a question typed there is
// asked about Memory and answered on the page, or starts a chat where page asks aren't answered.
// Everything Atlas knows opens every file a section at a time.
import { useId, useState } from "react";
import { type MemoryPoint, type PointKind, useMemoryOverview } from "../../api/memory";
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
import { deviceWord } from "../../lib/platform";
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
import { isQuestion, TextKey, useKeptWords } from "./memory-parts";
import { useMemoryQuestion } from "./use-memory-ask";
import { citeOf } from "./memory-words";
import { type Removed, useOverviewChanges } from "./use-overview-changes";

// The first panel gathers Everything's About you, Context, Preferences and Your voice, so it isn't
// called About you, one of them.
const GROUPS = [
  ["you", "You and how you work"],
  ["remembered", "What Atlas remembers"],
  ["briefs", "Your briefs"],
] as const;
type Group = (typeof GROUPS)[number][0];
/** Where the box at the end keeps a new line: a brief's note is asked for in chat. */
type KeptIn = Exclude<Group, "briefs">;

/** What each kind of memory is called, its mark, and how long its words can be. */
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
const labelOf = (p: MemoryPoint) => KIND[p.kind].label;

/** What each group holds: its label's title and accessible description, never printed (R88). */
const HOLDS: Record<Group, string> = {
  you: "Tell Atlas something about you or how you like things done.",
  remembered: "Facts about your work and life will appear here as Atlas learns them.",
  briefs:
    "Ask Atlas in chat which meetings get a brief, like “skip my internal meetings”, and it shows here.",
};

/** How many lines a panel shows before Show all. */
const SHORT = 6;
const WEEK_MS = 7 * 86_400_000;

/** A short panel that stands for all of it: a line from each kind in turn. */
function preview(list: readonly MemoryPoint[]): MemoryPoint[] {
  const kinds = new Map<PointKind, MemoryPoint[]>();
  for (const p of list) kinds.set(p.kind, [...(kinds.get(p.kind) ?? []), p]);
  const out: MemoryPoint[] = [];
  for (let i = 0; out.length < Math.min(SHORT, list.length); i++) {
    for (const bucket of kinds.values()) {
      const p = bucket[i];
      if (p && out.length < SHORT) out.push(p);
    }
  }
  return out;
}

export function MemoryOverview() {
  const read = useMemoryOverview();
  const navigator = useNavigator();
  const offline = useOffline();
  const changes = useOverviewChanges();
  const [find, setFind] = useState("");
  const points = read.data?.points ?? [];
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
  // Read, and nothing in any section (nor a line forgotten on this visit with its Undo).
  const nothing = !!read.data && points.length === 0 && changes.gone.length === 0;
  // One list the arrows walk (R88): every line's words, Show all and Everything Atlas knows.
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({
    fromRest: true,
  });
  return (
    <Page title="What Atlas knows" measure="read">
      {asking.asks.length > 0 && <Answers asks={asking.asks} source={spec.source} />}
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
      {/* R102: with nothing learned yet, one line says so; no empty section is drawn. */}
      {nothing && (
        <p className="m-0 text-row text-ink-2">Atlas hasn&apos;t learned anything yet.</p>
      )}
      {/* The one search field (R24, R88): its glass on the left; drawn once there is a memory to
          find (R102). */}
      {points.length > 0 && (
        <fieldset disabled={changes.edit !== null} className="m-0 min-w-0 border-0 p-0">
          <SearchField
            label="Find a memory"
            placeholder="Find a memory"
            value={find}
            search={false}
            onValue={setFind}
          />
        </fieldset>
      )}
      {changes.edit && !points.some((p) => p.id === changes.edit?.point.id) && (
        <Detached changes={changes} />
      )}
      <div ref={walkRef} onKeyDown={walkKeys} onFocus={walkFocus} className="flex flex-col gap-8">
        {GROUPS.map(([group, label]) => (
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
        <RememberBox changes={changes} onAsk={question} />
        <DontRelearn />
        {/* A quiet row with its chevron, as Documents' "How long documents stay" (R88); not
            drawn while Atlas has learned nothing (R102). */}
        <div hidden={nothing}>
          <QuietRow
            disabled={changes.edit !== null}
            onClick={() => navigator.go("memory", { tab: "you" })}
          >
            Everything Atlas knows
          </QuietRow>
        </div>
      </div>
    </Page>
  );
}

/** A fold row on the page (R99): 44 px, `text-meta`, a stop the arrows reach; its chevron when it
 * opens in place (`expanded`), its arrow when it goes elsewhere. */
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
        disabled={disabled}
        expanded={expanded}
        indent={false}
        onOpen={onClick}
      />
    </ul>
  );
}

/** You and how you work, or What Atlas remembers: a short list of its lines, the ones forgotten on this visit
 * with their Undo, and Show all. */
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
  points: readonly MemoryPoint[];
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
  // R102 (bar 13.5): a section with nothing in it is not drawn.
  const gone = changes.gone.some((g) => g.point.group === group);
  if (read && !loading && !gone && !points.some((p) => p.group === group)) return null;
  return (
    // A section on the page (R88): its label, then rows parted by a hairline. No box, no outline.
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
            <ul className="m-0 flex list-none flex-col p-0">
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

/** A row on the page (R2, R64): the hairline sits inside it, above its words, and steps aside
 * while the row is raised as the keyboard's place; the raise grows 12 px each side of the words
 * and moves nothing. */
const ROW = cn(
  "group/point relative rounded-[10px] [&+li>div]:border-t",
  "[:root[data-keyboard]_&:has([data-roving]:focus-visible)]:z-[1] [:root[data-keyboard]_&:has([data-roving]:focus-visible)]:-mx-3 [:root[data-keyboard]_&:has([data-roving]:focus-visible)]:bg-paper-2 [:root[data-keyboard]_&:has([data-roving]:focus-visible)]:px-3 [:root[data-keyboard]_&:has([data-roving]:focus-visible)]:[box-shadow:var(--shadow-raise)]",
  "[:root[data-keyboard]_&:has([data-roving]:focus-visible)>div]:border-transparent [:root[data-keyboard]_&:has([data-roving]:focus-visible)+li>div]:border-transparent",
);
const ROW_INNER = "border-hair-2 py-3";

/** One memory: its words (pressed, where it came from), Edit, Remove and Forget, and its editor. */
function PointRow({
  point,
  section,
  open,
  onOpen,
  changes,
}: {
  point: MemoryPoint;
  /** The panel it sits in: its kind isn't said again when it's the same words. */
  section: string;
  open: boolean;
  /** Where it came from shown, or not. */
  onOpen: (on: boolean) => void;
  changes: ReturnType<typeof useOverviewChanges>;
}) {
  const now = useNow(60_000);
  const offline = useOffline();
  const at = point.at ? Date.parse(point.at) : null;
  const fresh = at !== null && at <= now && at >= now - WEEK_MS;
  const cite = citeOf(point.source, point.at, new Date(now), deviceWord());
  const editing = changes.edit?.point.id === point.id;
  const resting = changes.busy || offline || changes.edit !== null;
  return (
    // Brand v5: the words are the row. No icon per line (they meant nothing a reader could use);
    // Edit, Remove and Forget wait until the row is pointed at or focused; new is said in words.
    <li className={ROW}>
      <div
        className={cn(
          ROW_INNER,
          "grid grid-cols-[minmax(0,1fr)_auto] items-start gap-3 max-[650px]:grid-cols-[minmax(0,1fr)]",
        )}
      >
        {/* New this week is said in words under it, never a dot. */}
        <div className="min-w-0">
          <button
            type="button"
            aria-expanded={open}
            onClick={() => onOpen(!open)}
            {...ROVING_ROW}
            className="w-full rounded-[6px] text-left leading-[1.55] outline-offset-4 [overflow-wrap:anywhere]"
          >
            {point.shown}
            {fresh && <span className="sr-only"> (new this week)</span>}
          </button>
          {/* Where it came from, always (the mother test: a reader should see why Atlas thinks it). */}
          <div className="mt-0.5 flex flex-wrap gap-x-2 text-faint text-ink-3">
            {[
              labelOf(point) !== section ? <span key="kind">{labelOf(point)}</span> : null,
              cite ? (
                <cite key="cite" className="not-italic">
                  {cite}
                </cite>
              ) : null,
              fresh ? (
                <span key="new" className="font-medium text-ink">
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
        {/* Edit, Remove and Forget wait until the row is pointed at or focused (round 8 sweep: a Forget on
          every line at rest read as a list to delete from); always there on a narrow window and while
          Forget asks (main's fade, on the keys' wrapper). */}
        <div className="flex gap-1 opacity-0 transition-opacity duration-150 group-focus-within/point:opacity-100 group-hover/point:opacity-100 has-[[role=group]]:opacity-100 max-[650px]:opacity-100">
          {/* A switch has no words to edit: Remove turns it off. */}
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
          {/* R26: a no is ghost text in the third ink, ink when touched. */}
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

/** A memory forgotten on this visit: its words struck, and Undo. */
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

/** Keep a new line in About you or in what Atlas remembers; a question is asked instead. */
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
    // One raised field in Routines' say box look (R88): the words, where they are kept as a menu
    // key, then Remember, a ghost key until there is something to keep.
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void add();
      }}
      className="flex min-h-[64px] items-center gap-2 rounded-[16px] bg-paper-2 py-2 pr-3 pl-4 shadow-(--shadow-ask) transition-shadow duration-200 max-[650px]:flex-wrap field-raise"
    >
      <input
        // The page's one act when it has no list: ArrowDown from rest lands here (Rule C.2).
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

/** The memory being edited dropped out of the list (it changed elsewhere): its words, kept, to
 * finish. */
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
